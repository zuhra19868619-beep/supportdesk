from django.core.management.base import BaseCommand
from tickets.review import process

class Command(BaseCommand):
    help="Process up to five due quality reviews"
    def handle(self,*args,**kwargs):
        for _ in range(5):
            if not process():
                break
