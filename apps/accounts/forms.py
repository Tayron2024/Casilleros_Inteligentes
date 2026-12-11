"""Formularios de autenticación y registro."""
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

User = get_user_model()


class LoginForm(AuthenticationForm):
    """Formulario de acceso con etiquetas y mensajes en español."""

    username = forms.CharField(
        label='Usuario',
        widget=forms.TextInput(
            attrs={
                'autocomplete': 'username',
                'autocapitalize': 'none',
                'autofocus': True,
                'placeholder': 'Tu usuario',
            }
        ),
    )
    password = forms.CharField(
        label='Contraseña',
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                'autocomplete': 'current-password',
                'placeholder': 'Tu contraseña',
            }
        ),
    )

    error_messages = {
        'invalid_login': 'Usuario o contraseña incorrectos.',
        'inactive': 'Esta cuenta está desactivada.',
    }


class RegisterForm(UserCreationForm):
    """Registro de usuario con correo obligatorio y único."""

    email = forms.EmailField(
        label='Correo electrónico',
        required=True,
        widget=forms.EmailInput(
            attrs={
                'autocomplete': 'email',
                'placeholder': 'tucorreo@ejemplo.com',
            }
        ),
    )

    class Meta:
        model = User
        fields = ('username', 'email', 'password1', 'password2')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'Usuario'
        self.fields['username'].widget.attrs.update(
            {'autocomplete': 'username', 'autocapitalize': 'none'}
        )
        self.fields['password1'].label = 'Contraseña'
        self.fields['password1'].widget.attrs.update(
            {'autocomplete': 'new-password'}
        )
        self.fields['password2'].label = 'Repetir contraseña'
        self.fields['password2'].widget.attrs.update(
            {'autocomplete': 'new-password'}
        )

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Ya existe una cuenta con este correo.')
        return email

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('Ese nombre de usuario ya está en uso.')
        return username

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        if commit:
            user.save()
        return user
