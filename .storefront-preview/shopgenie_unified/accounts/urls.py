from django.urls import path
from .views import (
    CurrentUserView,
    LoginView,
    RegisterCustomerView,
    RegisterOwnerView,
    RefreshTokenView,
    WorkerLoginView,
    VerifyEmailView,
    ResendVerificationView,
    PasswordResetRequestView,
    PasswordResetConfirmView,
)

urlpatterns = [
    path("login/", LoginView.as_view(), name="login"),
    path("me/", CurrentUserView.as_view(), name="current-user"),
    path("worker-login/", WorkerLoginView.as_view(), name="worker-login"),
    path("register/customer/", RegisterCustomerView.as_view(), name="register-customer"),
    path("register/owner/", RegisterOwnerView.as_view(), name="register-owner"),
    path("refresh/", RefreshTokenView.as_view(), name="refresh-token"),
    path("email-verification/confirm/", VerifyEmailView.as_view(), name="email-verification-confirm"),
    path("email-verification/resend/", ResendVerificationView.as_view(), name="email-verification-resend"),
    path("password-reset/request/", PasswordResetRequestView.as_view(), name="password-reset-request"),
    path("password-reset/confirm/", PasswordResetConfirmView.as_view(), name="password-reset-confirm"),
]