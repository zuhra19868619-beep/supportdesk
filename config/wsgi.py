"""
WSGI config for config project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/6.1/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

application = get_wsgi_application()

# Start in the serving worker, not in management commands or the pre-fork master.
from django.core.signals import request_started
from tickets.draft_clock import start
request_started.connect(start, dispatch_uid="supportdesk.drafts")
