from .settings import *
import os
DATABASES={"default":{"ENGINE":"django.db.backends.sqlite3","NAME":":memory:"}}
PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"]
ALLOWED_HOSTS=["testserver","localhost","127.0.0.1"]
SECURE_SSL_REDIRECT=False
os.environ["CLOUDFLARE_API_TOKEN"]=""
os.environ.setdefault("SUPPORTDESK_OTP_SECRET","test-only-otp-secret-"+"x"*32)
