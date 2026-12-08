from django.urls import path,include
from django.contrib import admin
from rest_framework_simplejwt.views import TokenRefreshView
from users.token_serializers import CustomTokenObtainPairView

urlpatterns = [
    path('api/', include('tickets.urls')),
    path('api/', include('users.urls')),
    path('admin/', admin.site.urls),
    path('api/token/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
]
