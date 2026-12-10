"""Формы: проверка данных, которые вводит пользователь (ЛЗ 6, серверная валидация).

Форма делает три вещи: рисует поля, проверяет введённое и возвращает чистые данные (cleaned_data).
Проверка выполняется на СЕРВЕРЕ — на проверки в браузере полагаться нельзя, их можно обойти.
"""
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import TimeSlot

User = get_user_model()


class RegisterForm(UserCreationForm):
    """Форма регистрации (ЛЗ 6, 7). Наследует UserCreationForm: она уже умеет проверять пароль
    (длина, не слишком простой, два поля совпадают) и хэшировать его. Мы добавили email и имя."""

    email = forms.EmailField(label="Email", required=True)
    first_name = forms.CharField(label="Имя", max_length=150, required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "email")

    def clean_email(self):
        """Проверка одного поля: clean_<имя поля>. Email должен быть уникальным без учёта регистра."""
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Пользователь с таким email уже зарегистрирован.")
        return email


class RememberLoginForm(AuthenticationForm):
    """Форма входа с флажком «Запомнить меня» (управляет сроком жизни сессии)."""

    remember_me = forms.BooleanField(label="Запомнить меня на 14 дней", required=False)


class SlotForm(forms.ModelForm):
    """Форма слота для админа. ModelForm строит поля и проверки по модели TimeSlot сама;
    дополнительно работает TimeSlot.clean() (время окончания позже начала, вместимость >= 1).
    widgets подключают удобные HTML-поля выбора даты и времени."""

    class Meta:
        model = TimeSlot
        fields = ("title", "date", "start_time", "end_time", "capacity", "is_active")
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "start_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "end_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }


class BookingCommentForm(forms.Form):
    """Простая форма (не ModelForm) с одним полем: комментарий не длиннее 200 символов."""

    comment = forms.CharField(label="Комментарий", max_length=200, required=False)
