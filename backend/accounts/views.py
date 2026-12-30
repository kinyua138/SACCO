import base64
import os
import hmac
import hashlib
import struct
import time

from django.contrib.auth import get_user_model
from django.contrib.auth.views import LoginView as DjangoLoginView
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from .forms import AccountSignupForm


def verify_totp(secret, code, interval=30, window=1):
    if not secret or not code:
        return False
    try:
        key = base64.b32decode(secret.upper() + "=" * ((8 - len(secret) % 8) % 8))
        code = str(code).strip()
        if not code.isdigit() or len(code) != 6:
            return False
        counter = int(time.time()) // interval
        for offset in range(-window, window + 1):
            value = struct.pack(">Q", counter + offset)
            digest = hmac.new(key, value, hashlib.sha1).digest()
            byte = digest[-1] & 15
            binary = struct.unpack(">I", digest[byte:byte + 4])[0] & 0x7FFFFFFF
            if str(binary % 1000000).zfill(6) == code:
                return True
    except (ValueError, TypeError, struct.error):
        return False
    return False


class LoginView(DjangoLoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def form_valid(self, form):
        user = form.get_user()
        if user.locked_until and user.locked_until > timezone.now():
            form.add_error(None, "This account is temporarily locked. Try again later.")
            return self.form_invalid(form)
        from system_settings.models import SystemSetting
        settings = SystemSetting.get_solo()
        if settings.mfa_required and not user.mfa_enabled:
            form.add_error(None, "MFA setup is required for this account. Ask an administrator to enable it.")
            return self.form_invalid(form)
        if user.mfa_enabled:
            code = self.request.POST.get("mfa_code", "").strip()
            if not verify_totp(user.mfa_secret, code):
                form.add_error(None, "Enter a valid authenticator code.")
                return self.form_invalid(form)
        user.failed_login_count = 0
        user.locked_until = None
        user.save(update_fields=["failed_login_count", "locked_until"])
        return super().form_valid(form)

    def form_invalid(self, form):
        username = self.request.POST.get("username", "").strip()
        if username:
            user_model = get_user_model()
            try:
                user = user_model.objects.get(username__iexact=username)
                from system_settings.models import SystemSetting
                limit = SystemSetting.get_solo().login_lockout_attempts
                user.failed_login_count += 1
                if user.failed_login_count >= limit:
                    from datetime import timedelta
                    user.locked_until = timezone.now() + timedelta(minutes=15)
                    user.failed_login_count = 0
                user.save(update_fields=["failed_login_count", "locked_until"])
            except user_model.DoesNotExist:
                pass
        return super().form_invalid(form)


def signup(request):
    if request.user.is_authenticated:
        return redirect("dashboard:index")
    if request.method == "POST":
        form = AccountSignupForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Account submitted for administrator approval.")
            return redirect("accounts:login")
    else:
        form = AccountSignupForm()
    return render(request, "accounts/signup.html", {"form": form})


@login_required
def security_settings(request):
    user = request.user
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "enable" and not user.mfa_enabled:
            secret = base64.b32encode(os.urandom(20)).decode("ascii").rstrip("=")
            code = request.POST.get("mfa_code", "").strip()
            user.mfa_secret = secret
            if verify_totp(secret, code):
                user.mfa_enabled = True
                user.save(update_fields=["mfa_secret", "mfa_enabled"])
                messages.success(request, "Authenticator MFA enabled.")
            else:
                user.save(update_fields=["mfa_secret"])
                messages.info(request, f"Enter this setup secret in your authenticator app: {secret}")
        elif action == "disable":
            user.mfa_enabled = False
            user.mfa_secret = ""
            user.save(update_fields=["mfa_enabled", "mfa_secret"])
            messages.success(request, "Authenticator MFA disabled.")
        return redirect("accounts:security")
    return render(request, "accounts/security.html", {"mfa_enabled": user.mfa_enabled, "mfa_secret": user.mfa_secret if not user.mfa_enabled else ""})
