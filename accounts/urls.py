from django.contrib.auth.views import LogoutView
from django.urls import path

from accounts import views

app_name = "accounts"

urlpatterns = [
    path("prihlaseni/", views.RoofLoginView.as_view(), name="login"),
    path("odhlaseni/", LogoutView.as_view(), name="logout"),
    path("registrace/", views.signup, name="signup"),
]
