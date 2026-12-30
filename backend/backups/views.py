import hashlib
import shutil
import sqlite3
import zipfile
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from audit.services import record_event

from .models import BackupRecord


def _create_backup(request):
	record = BackupRecord.objects.create(created_by=request.user, kind="database_and_media")
	archive_dir = Path(settings.BASE_DIR) / "backups" / "archives"
	archive_dir.mkdir(parents=True, exist_ok=True)
	filename = f"sacco-backup-{timezone.now().strftime('%Y%m%d-%H%M%S')}-{record.pk}.zip"
	archive_path = archive_dir / filename
	try:
		with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
			if settings.DATABASES["default"]["ENGINE"].endswith("sqlite3"):
				database_path = Path(settings.DATABASES["default"]["NAME"])
				if database_path.exists():
					snapshot_path = archive_dir / f"database-{record.pk}.sqlite3"
					source = sqlite3.connect(str(database_path), timeout=30)
					snapshot = sqlite3.connect(str(snapshot_path))
					source.backup(snapshot)
					snapshot.close()
					source.close()
					archive.write(snapshot_path, "database.sqlite3")
					snapshot_path.unlink(missing_ok=True)
			media_root = Path(settings.MEDIA_ROOT)
			if media_root.exists():
				for path in media_root.rglob("*"):
					if path.is_file():
						archive.write(path, Path("media") / path.relative_to(media_root))
		digest = hashlib.sha256()
		with archive_path.open("rb") as archive_file:
			for chunk in iter(lambda: archive_file.read(1024 * 1024), b""):
				digest.update(chunk)
		record.status = BackupRecord.Status.COMPLETED
		record.filename = filename
		record.archive_path = str(archive_path)
		record.sha256 = digest.hexdigest()
		record.byte_size = archive_path.stat().st_size
		record.completed_at = timezone.now()
	except Exception as exc:
		record.status = BackupRecord.Status.FAILED
		record.error = str(exc)
		record.completed_at = timezone.now()
	record.save()
	return record


@role_required("administrator")
def backup_index(request):
	record_event(request, "backup.view")
	return render(request, "backups/index.html", {"backups": BackupRecord.objects.all()[:100]})


@role_required("administrator")
@require_POST
def backup_create(request):
	record = _create_backup(request)
	record_event(request, "backup.create", details={"backup_id": record.pk, "status": record.status})
	messages.success(request, "Backup created successfully.") if record.status == BackupRecord.Status.COMPLETED else messages.error(request, f"Backup failed: {record.error}")
	return redirect("backups:index")


@role_required("administrator")
def backup_download(request, backup_id):
	record = get_object_or_404(BackupRecord, pk=backup_id, status=BackupRecord.Status.COMPLETED)
	path = Path(record.archive_path)
	if not path.exists():
		raise Http404("Backup archive is missing.")
	record_event(request, "backup.download", details={"backup_id": record.pk})
	return FileResponse(path.open("rb"), as_attachment=True, filename=record.filename)


@role_required("administrator")
@require_POST
def backup_restore(request, backup_id):
	record = get_object_or_404(BackupRecord, pk=backup_id, status=BackupRecord.Status.COMPLETED)
	if request.POST.get("confirm") != "RESTORE":
		messages.error(request, "Type RESTORE to confirm database restoration.")
		return redirect("backups:index")
	archive_path = Path(record.archive_path)
	if not archive_path.exists():
		messages.error(request, "Backup archive is missing.")
		return redirect("backups:index")
	if not settings.DATABASES["default"]["ENGINE"].endswith("sqlite3"):
		messages.error(request, "Automated restore is currently implemented for SQLite only.")
		return redirect("backups:index")
	try:
		database_path = Path(settings.DATABASES["default"]["NAME"])
		with zipfile.ZipFile(archive_path) as archive:
			with archive.open("database.sqlite3") as source:
				temporary = database_path.with_suffix(".restore.sqlite3")
				with temporary.open("wb") as target:
					shutil.copyfileobj(source, target)
				connection = sqlite3.connect(str(temporary))
				integrity = connection.execute("PRAGMA integrity_check;").fetchone()[0]
				connection.close()
				if integrity != "ok":
					raise sqlite3.DatabaseError("Backup database failed integrity check")
				temporary.replace(database_path)
		record_event(request, "backup.restore", details={"backup_id": record.pk})
		messages.success(request, "Database restored from backup. Restart the application for the connection pool to refresh.")
	except Exception as exc:
		messages.error(request, f"Restore failed: {exc}")
	return redirect("backups:index")
