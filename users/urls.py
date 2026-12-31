from django.urls import path
from .views import RegisterView, CurrentUserView

from . import identity
from .google_auth import GoogleLogin, GoogleNonce
from .otp import VerifyCode, ResendCode
from .staff_admin import SecurityJournal, StaffDirectory

urlpatterns = [
    path('staff/security/', StaffDirectory.as_view()),
    path('staff/security/<int:pk>/', StaffDirectory.as_view(http_method_names=['patch'])),
    path('staff/security-events/', SecurityJournal.as_view()),
    path('token/otp/verify/', VerifyCode.as_view()),
    path('token/otp/resend/', ResendCode.as_view()),
    path('signin/options/', identity.options),
    path('signin/google/nonce/', GoogleNonce.as_view()),
    path('signin/google/', GoogleLogin.as_view()),
    path('signin/exchange/', identity.exchange),
    path('signin/<str:provider>/start/', identity.start),
    path('signin/<str:provider>/callback/', identity.callback),
    path('register/', RegisterView.as_view(), name='register'),
    path('me/', CurrentUserView.as_view(), name='current-user'),
]