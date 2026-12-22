from datetime import timedelta
from django.db import transaction
from django.db.models import Count,Q
from django.utils import timezone
from .models import Rule,Policy,Ticket,DeskCase,DeskEvent
from .team import policy,User

def candidates(rule):
    rows=Ticket.objects.filter(status="new",ai_enabled=False,desk__assignee__isnull=True,
        priority__gte=rule.priority,created_at__lte=timezone.now()-timedelta(minutes=rule.minutes))
    return rows if not rule.pk else rows.exclude(pk__in=rule.processed.values("pk"))

@transaction.atomic
def apply_rule(rule_id,pk):
    rule=Rule.objects.select_for_update().filter(enabled=True,pk=rule_id).first()
    if rule is None:
        return
    ticket=Ticket.objects.select_for_update().get(pk=pk)
    if not candidates(rule).filter(pk=pk).exists():
        return
    ticket.priority=max(ticket.priority,rule.raise_to)
    ticket.save(update_fields=["priority"])
    rule.processed.add(ticket)
    ticket.team_entries.create(task=True,text=f"Правило #{rule.pk}: обращение #{pk} ожидает сотрудника")
    DeskEvent.objects.create(ticket=ticket,kind="rule",detail=str(rule.pk))

@transaction.atomic
def assign(pk):
    config=Policy.objects.select_for_update().get(pk=1)
    if not config.auto_assign:
        return
    t=Ticket.objects.select_for_update().filter(pk=pk,status="new",ai_enabled=False).first()
    if not t:
        return
    agents=User.objects.filter(role="manager",is_active=True,operator__isnull=False,
        presence__seen__gte=timezone.now()-timedelta(seconds=45)).annotate(
        load=Count("cases",filter=Q(cases__ticket__status__in=["new","in_progress"]))).filter(load__lt=config.capacity).order_by("load","pk")
    agent=agents.first()
    if not agent:
        return
    case,_=DeskCase.objects.get_or_create(ticket=t)
    if case.assignee_id:
        return
    case.assignee=agent
    case.save(update_fields=["assignee"])
    t.status="in_progress"
    t.save(update_fields=["status","updated_at"])
    DeskEvent.objects.create(ticket=t,kind="assign",detail=f"Минимум активных: {agent.load}, сотрудник #{agent.pk}")

def run_rules():
    for rule in Rule.objects.filter(enabled=True):
        for pk in list(candidates(rule).values_list("pk",flat=True)[:100]):
            apply_rule(rule.pk,pk)
    if policy().auto_assign:
        rows=Ticket.objects.filter(status="new",ai_enabled=False,desk__assignee__isnull=True).order_by("-priority","pk")
        for pk in list(rows.values_list("pk",flat=True)[:100]):
            assign(pk)
