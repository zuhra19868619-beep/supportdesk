
from django.contrib.auth import get_user_model
from django.db import transaction
from tickets.team import chief
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework import generics, serializers
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

User = get_user_model()


class RegisterSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, min_length=8, trim_whitespace=False)

    class Meta:
        model = User
        fields = ['username', 'email', 'password']

    def validate_username(self,value):
        if '@' in value and User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError('Имя уже занято.')
        return value

    def create(self, validated_data):
        return User.objects.create_user(
            **validated_data,
            role='user'
        )


class RegisterView(generics.CreateAPIView):
    queryset = User.objects.all()
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]
    authentication_classes = []

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        # Registration never grants a privileged role or a manager-code claim.
        refresh = RefreshToken.for_user(user)
        refresh['role'] = user.role
        refresh['username'] = user.username
        return Response({
            **serializer.data, 'role': user.role,
            'access': str(refresh.access_token), 'refresh': str(refresh),
        }, status=201, headers={'Cache-Control': 'no-store'})


class CurrentUserView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({
            'id': request.user.id,
            'username': request.user.username,
            'email': request.user.email if request.user.role!='manager' else None,
            'role': request.user.role, 'chief':chief(request.user), 'analytics':getattr(getattr(request.user,'operator',None),'analytics',False),
        })
