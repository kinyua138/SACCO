from django.test import RequestFactory, TestCase

from accounts.models import User
from members.models import Member
from .models import AuditEvent
from .services import record_event


class AuditEventTests(TestCase):
	def test_event_captures_actor_target_and_request_metadata(self):
		user = User.objects.create_user(username="audit-user", password="test-password")
		member = Member.objects.create(full_name="Audited member")
		request = RequestFactory().get("/members/1/", HTTP_USER_AGENT="SACCO test client")
		request.user = user

		event = record_event(request, "member.profile_view", member, {"source": "test"})

		self.assertEqual(AuditEvent.objects.count(), 1)
		self.assertEqual(event.user, user)
		self.assertEqual(event.target_type, "members.member")
		self.assertEqual(event.target_id, str(member.pk))
		self.assertEqual(event.remote_address, "127.0.0.1")
		self.assertEqual(event.details, {"source": "test"})
