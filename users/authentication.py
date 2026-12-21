from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.exceptions import AuthenticationFailed
from .models import ManagerCode


class SessionAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if not user.has_usable_password():
            raise AuthenticationFailed('Зарегистрируйтесь или войдите в аккаунт.')
        if user.role == 'manager':
            operator=getattr(user,'operator',None)
            if operator:
                if validated_token.get('operator_id')!=operator.pk:
                    raise AuthenticationFailed('Войдите снова.')
                return user
            import os
            from tickets.team import chief
            if os.getenv('CHIEF_OTP_EMAIL') and os.getenv('CHIEF_OTP_ENABLED') == '1' and chief(user) and not validated_token.get('email_verified_login'):
                raise AuthenticationFailed('Подтвердите вход по почте.')
            code_id = validated_token.get('manager_code_id')
            if not code_id or not ManagerCode.objects.filter(user=user, pk=code_id).exists():
                raise AuthenticationFailed('Войдите с кодом менеджера.')
        return user
