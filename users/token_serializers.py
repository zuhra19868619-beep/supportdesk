from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, Throttled
from rest_framework_simplejwt.serializers import TokenObtainSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from .models import ManagerCode


class CustomTokenObtainPairSerializer(TokenObtainSerializer):
    manager_code = serializers.RegexField(r'^[0-9]{8}$', required=False, write_only=True)
    confirm_code = serializers.CharField(required=False, write_only=True, max_length=8)
    default_error_messages = {'no_active_account': 'Проверьте логин и пароль.'}

    def validate(self, attrs):
        from tickets.models import Operator
        address=attrs['username'].lower()
        if '@' in address and Operator.objects.filter(user__username=address).exists():
            attrs['username']=address
        super().validate(attrs)
        operator = getattr(self.user,'operator',None)
        manager = self.user.role == 'manager' and not operator
        from tickets.team import chief
        from .identity import mail_login
        import os
        email_mode = bool(manager and os.getenv('CHIEF_OTP_EMAIL') and os.getenv('CHIEF_OTP_ENABLED') == '1' and chief(self.user))
        if email_mode:
            record = mail_login(self.user, attrs.get('manager_code'))
            if not record:
                return {'challenge':'mail'}
        elif manager:
            record = ManagerCode.objects.filter(user=self.user).first()
            code = attrs.get('manager_code')
            if not code:
                return {'challenge': 'verify' if record else 'setup'}

            if not record:
                if attrs.get('confirm_code') != code or code == attrs['password']:
                    raise serializers.ValidationError({
                        'detail': 'Повторите код точно и выберите код, отличный от пароля.'
                    })
                record, _ = ManagerCode.objects.get_or_create(
                    user=self.user, defaults={'encoded': make_password(code)}
                )

            key = f'manager-code:{self.user.pk}'
            cache.add(key, 0, 300)
            if cache.incr(key) > 5:
                raise Throttled(detail='Слишком много попыток. Подождите 5 минут.')
            if not check_password(code, record.encoded):
                raise AuthenticationFailed('Неверный код менеджера.')
            cache.delete(key)

        refresh = RefreshToken.for_user(self.user)
        refresh['role'] = self.user.role
        if operator:
            refresh['operator_id']=operator.pk
        refresh['username'] = self.user.username
        if manager:
            refresh['email_verified_login'] = email_mode
            refresh['manager_code_id'] = record.pk
        return {
            'refresh': str(refresh), 'access': str(refresh.access_token),
            'role': self.user.role, 'username': self.user.username,
        }


class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer
