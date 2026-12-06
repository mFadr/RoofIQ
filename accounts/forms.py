from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User


class SignUpForm(UserCreationForm):
    email = forms.EmailField(required=False, label="E-mail (nepovinný)")

    class Meta:
        model = User
        fields = ("username", "email")
