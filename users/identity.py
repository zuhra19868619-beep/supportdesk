import os
import secrets
from datetime import timedelta
from urllib.parse import urlencode

import jwt
import requests
from django.contrib.auth.hashers import make_password, check_password
from django.core.signing import BadSignature
from django.db import transaction, IntegrityError
from django.http import JsonResponse, Http404
from django.shortcuts import redirect
from django.utils.timezone import now
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from rest_framework.exceptions import AuthenticationFailed, Throttled, APIException
from rest_framework_simplejwt.tokens import RefreshToken
from .models import User, ManagerCode, MailChallenge, CustomerIdentity

SITE = 'https://supportdesk-9ndm.onrender.com'
PROVIDERS = {
    'google': ('https://accounts.google.com/o/oauth2/v2/auth',
               'https://oauth2.googleapis.com/token',
               'https://www.googleapis.com/oauth2/v3/certs', 'https://accounts.google.com'),
    'apple': ('https://appleid.apple.com/auth/authorize',
              'https://appleid.apple.com/auth/token',
              'https://appleid.apple.com/auth/keys', 'https://appleid.apple.com'),
}


def mail_login(user, code):
    target = os.environ['CHIEF_OTP_EMAIL']
    if not code:
        with transaction.atomic():
            User.objects.select_for_update().get(pk=user.pk)
            old = MailChallenge.objects.filter(user=user).first()
            if old and old.created > now()-timedelta(seconds=60):
                raise Throttled(detail='Подождите минуту перед повторной отправкой.')
            value = f'{secrets.randbelow(100000000):08d}'
            row, _ = MailChallenge.objects.update_or_create(user=user, defaults={
                'encoded': make_password(value), 'created': now(), 'attempts': 0})
        try:
            requests.post('https://api.resend.com/emails', timeout=10,
                headers={'Authorization': 'Bearer '+os.environ['RESEND_API_KEY']},
                json={'from': os.environ['RESEND_FROM'], 'to': [target],
                      'subject': 'Вход в SupportDesk',
                      'text': f'Ваш код: {value}. Действует 5 минут. Никому его не сообщайте.'}
            ).raise_for_status()
        except (KeyError, requests.RequestException):
            MailChallenge.objects.filter(pk=row.pk, encoded=row.encoded).delete()
            raise APIException('Не удалось отправить код. Проверьте настройки почты.')
        return None
    with transaction.atomic():
        row = MailChallenge.objects.select_for_update().filter(user=user).first()
        if row and row.created > now()-timedelta(minutes=5) and row.attempts < 5:
            if check_password(code, row.encoded):
                row.delete()
                return ManagerCode.objects.get_or_create(user=user, defaults={'encoded': make_password(None)})[0]
            row.attempts += 1
            row.save(update_fields=['attempts'])
    raise AuthenticationFailed('Неверный или просроченный код. Запросите новый код через «Назад».')


def keys(provider):
    return [os.getenv(provider.upper()+'_CLIENT_'+part) for part in ('ID','SECRET')]


@never_cache
@require_GET
def options(request):
    return JsonResponse({p: all(keys(p)) for p in PROVIDERS})


def callback_url(p):
    return SITE+'/api/signin/'+p+'/callback/'


@never_cache
@require_GET
def start(request, provider):
    if provider not in PROVIDERS or not all(keys(provider)):
        raise Http404
    state, nonce = secrets.token_urlsafe(), secrets.token_urlsafe()
    params = dict(client_id=keys(provider)[0], redirect_uri=callback_url(provider),
                  response_type='code', state=state, nonce=nonce, scope='openid email')
    if provider == 'apple':
        params.update(response_mode='form_post', scope='email')
    result = redirect(PROVIDERS[provider][0]+'?'+urlencode(params))
    result.set_signed_cookie('__Host-login', state+':'+nonce, salt=provider,
                             max_age=600, secure=True, httponly=True, samesite='None')
    return result


@transaction.atomic
def customer(provider, claims):
    link = CustomerIdentity.objects.filter(provider=provider, subject=claims['sub']).first()
    if link:
        return link.user
    email = claims.get('email','').strip().lower()
    if not email or claims.get('email_verified') not in (True,'true'):
        raise ValueError()
    if User.objects.filter(email__iexact=email).exists() or User.objects.filter(username__iexact=email).exists():
        raise ValueError()
    account = User.objects.create_user(username='Клиент_'+secrets.token_hex(8),
        password=secrets.token_urlsafe(48), email=email, role='user')
    CustomerIdentity.objects.create(user=account, provider=provider, subject=claims['sub'])
    return account


@csrf_exempt
@never_cache
def callback(request, provider):
    if provider not in PROVIDERS or not all(keys(provider)):
        raise Http404
    data = request.POST if provider=='apple' else request.GET
    try:
        state, nonce = request.get_signed_cookie('__Host-login', salt=provider, max_age=600).split(':')
        if not secrets.compare_digest(state, data['state']) or not data['code']:
            raise ValueError()
        _, endpoint, jwks, issuer = PROVIDERS[provider]
        client, secret = keys(provider)
        response = requests.post(endpoint, timeout=10, data=dict(client_id=client,
            client_secret=secret, code=data['code'], redirect_uri=callback_url(provider),
            grant_type='authorization_code'))
        response.raise_for_status()
        token = response.json()['id_token']
        key = jwt.PyJWKClient(jwks, timeout=10).get_signing_key_from_jwt(token)
        claims = jwt.decode(token, key.key, algorithms=['RS256'], audience=client,
            issuer=issuer, options={'require':['exp','iat','sub','nonce'], 'strict_aud':True})
        if claims['nonce'] != nonce or claims.get('azp',client) != client:
            raise ValueError()
        account = customer(provider, claims)
        if not account.is_active or account.role != 'user' or account.is_staff or account.is_superuser:
            raise ValueError()
        request.session.flush()
        request.session['customer_login'] = account.pk
        result = redirect('/?signin=done')
    except (ValueError, KeyError, TypeError, BadSignature, jwt.PyJWTError, requests.RequestException, IntegrityError):
        result = redirect('/?signin=failed')
    result.delete_cookie('__Host-login', samesite='None')
    return result


@csrf_exempt
@never_cache
@require_POST
def exchange(request):
    if request.headers.get('Origin') != SITE or request.headers.get('X-Login') != 'customer':
        return JsonResponse({},status=403)
    pk = request.session.pop('customer_login', None)
    request.session.flush()
    account = User.objects.filter(pk=pk, role='user', is_active=True, is_staff=False, is_superuser=False).first()
    if not account:
        return JsonResponse({},status=403)
    token = RefreshToken.for_user(account)
    return JsonResponse({'access':str(token.access_token),'refresh':str(token)})
