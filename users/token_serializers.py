from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework_simplejwt.settings import api_settings

from .models import StaffSecurity, User
from .otp import check_staff, start, tokens
from .staff_security import audit, enforce_rate


class CustomTokenObtainPairSerializer(TokenObtainSerializer):
    default_error_messages={"no_active_account":"Проверьте логин и пароль."}

    def validate(self,attrs):
        request=self.context["request"]
        name=attrs[self.username_field].strip()[:254]
        staff=User.objects.filter(role="manager",username__iexact=name).order_by("pk").first()
        if not staff and "@" in name:
            link=StaffSecurity.objects.select_related("user").filter(email=name.lower(),user__role="manager").first()
            staff=link.user if link else None
        enforce_rate(request,"password",staff.pk if staff else name.casefold(),timezone.now(),staff)
        attrs[self.username_field]=staff.username if staff else name
        try:
            super().validate(attrs)
        except AuthenticationFailed:
            audit(request,"password_failed",staff)
            raise
        if self.user.role=="manager":
            return start(request,self.user)
        audit(request,"customer_login_ok",self.user)
        return tokens(self.user)


class NoStore:
    def finalize_response(self,request,response,*args,**kwargs):
        response=super().finalize_response(request,response,*args,**kwargs)
        response["Cache-Control"]="no-store"
        return response


class CustomTokenObtainPairView(NoStore,TokenObtainPairView):
    serializer_class=CustomTokenObtainPairSerializer


class StaffAwareRefreshSerializer(TokenRefreshSerializer):
    def validate(self,attrs):
        refresh=RefreshToken(attrs["refresh"])
        uid=refresh.get(api_settings.USER_ID_CLAIM)
        user=User.objects.filter(**{api_settings.USER_ID_FIELD:uid}).first() if uid is not None else None
        if not user or not user.is_active or not user.has_usable_password():
            raise AuthenticationFailed("Войдите снова.")
        check_staff(user,refresh)
        return super().validate(attrs)


class StaffAwareRefreshView(NoStore,TokenRefreshView):
    serializer_class=StaffAwareRefreshSerializer
