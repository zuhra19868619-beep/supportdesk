from django.core.management.base import BaseCommand
from tickets.incidents import scan

class Command(BaseCommand):
    help="Scan recent tickets for incident spikes"
    def handle(self,*args,**kwargs):
        scan()
        from tickets.routing import run_rules
        run_rules()
