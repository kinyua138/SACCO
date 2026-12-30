from django import forms
from django.contrib.auth import get_user_model


class AccountSignupForm(forms.ModelForm):
    password1 = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        min_length=12,
    )
    password2 = forms.CharField(
        label="Confirm password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = get_user_model()
        fields = ("username", "first_name", "last_name", "email", "department", "phone")
        widgets = {
            "username": forms.TextInput(attrs={"autocomplete": "username"}),
            "first_name": forms.TextInput(attrs={"autocomplete": "given-name"}),
            "last_name": forms.TextInput(attrs={"autocomplete": "family-name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "phone": forms.TextInput(attrs={"autocomplete": "tel"}),
        }

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("The passwords do not match.")
        return password2

    def save(self, commit=True):
        user_model = get_user_model()
        is_first_account = not user_model.objects.exists()
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        if is_first_account:
            user.role = user_model.Role.ADMINISTRATOR
            user.is_active = True
            user.is_staff = True
            user.is_superuser = True
        else:
            user.role = user_model.Role.READ_ONLY
            user.is_active = False
            user.is_staff = False
            user.is_superuser = False
        if commit:
            user.save()
        return user
