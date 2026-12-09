from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import TimeSlot

User = get_user_model()


class RegisterForm(UserCreationForm):
    email = forms.EmailField(label="Email", required=True)
    first_name = forms.CharField(label="Имя", max_length=150, required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Пользователь с таким email уже зарегистрирован.")
        return email


class RememberLoginForm(AuthenticationForm):
    """Форма входа с флажком «Запомнить меня» (управляет сроком жизни сессии)."""

    remember_me = forms.BooleanField(label="Запомнить меня на 14 дней", required=False)


class SlotForm(forms.ModelForm):
    class Meta:
        model = TimeSlot
        fields = ("title", "date", "start_time", "end_time", "capacity", "is_active")
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "start_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "end_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }


class BookingCommentForm(forms.Form):
    comment = forms.CharField(label="Комментарий", max_length=200, required=False)
