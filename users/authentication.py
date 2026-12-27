from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.exceptions import AuthenticationFailed



class SessionAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if not user.has_usable_password():
            raise AuthenticationFailed("Зарегистрируйтесь или войдите в аккаунт.")
        from .otp import check_staff
        check_staff(user,validated_token)
        return user
