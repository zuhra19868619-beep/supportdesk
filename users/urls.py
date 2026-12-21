from django.urls import path
from .views import RegisterView, CurrentUserView

from . import identity

urlpatterns = [
    path('signin/options/', identity.options),
    path('signin/exchange/', identity.exchange),
    path('signin/<str:provider>/start/', identity.start),
    path('signin/<str:provider>/callback/', identity.callback),
    path('register/', RegisterView.as_view(), name='register'),
    path('me/', CurrentUserView.as_view(), name='current-user'),
]