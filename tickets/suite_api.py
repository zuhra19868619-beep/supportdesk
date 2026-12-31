from datetime import timedelta
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView
from users.models import SecurityEvent, User
from . import suite
from .models import (AgentAction, AgentVersion, ApprovedExample, Article, Comment, CustomerProfile, DeskEvent, DigitalAgent,
                     LabRun, ProfileFact, Ticket)
from .team import ChiefOnly


class CardAccess(BasePermission):
    """Owner, or a manager explicitly granted analytics."""
    def has_permission(self, request, view):
        if ChiefOnly().has_permission(request, view):
            return True
        u = request.user
        return bool(u.is_authenticated and u.role == "manager" and getattr(getattr(u, "operator", None), "analytics", False))


CARD_VIEWS = {"customers", "card"}
CARD_OPS = {"profile_set", "profile_clear", "fact_hide", "profile_rebuild"}
LANG = {"ru": "русский", "uz": "узбекский", "en": "английский"}
BREV = {"short": "краткий стиль", "detailed": "подробный стиль"}


def audit(user, kind, detail, ticket=None):
    DeskEvent.objects.create(actor=user, kind=kind, detail=detail[:160], ticket=ticket)


def card(customer):
    profile = suite.rebuild(customer)
    tickets = Ticket.objects.filter(author=customer)
    events = []
    for e in SecurityEvent.objects.filter(user=customer).order_by("-pk")[:30]:
        events.append(dict(at=e.created, kind="security", title=e.kind, source="SecurityEvent #%d" % e.pk))
    for t in tickets.order_by("-pk")[:30]:
        events.append(dict(at=t.created_at, kind="ticket", title="Создано обращение #%d «%s»" % (t.pk, t.title[:60]), source="Ticket #%d" % t.pk))
    for c in Comment.objects.filter(ticket__author=customer).select_related("author").order_by("-pk")[:60]:
        if c.is_ai:
            who, title = "ai", "Ответ ИИ в обращении #%d" % c.ticket_id
        elif c.author_id == customer.pk:
            who, title = "customer", "Сообщение клиента в обращении #%d" % c.ticket_id
        else:
            who, title = "staff", "Ответ сотрудника %s в обращении #%d" % (c.author.username if c.author else "—", c.ticket_id)
        events.append(dict(at=c.created_at, kind=who, title=title, source="Comment #%d" % c.pk))
    events.sort(key=lambda x: x["at"], reverse=True)
    last_google = SecurityEvent.objects.filter(user=customer, kind__in=["google_login_ok", "google_register_ok"]).order_by("-pk").first()
    open_n = tickets.exclude(status__in=suite.FINAL).count()
    facts = [dict(id=f.pk, kind=f.kind, text=f.text, status=f.status, as_of=f.seen) for f in profile.facts.filter(hidden=False).order_by("kind", "-seen")]
    insights = []
    stamp = profile.updated
    if profile.language:
        insights.append(dict(key="language", text="Язык общения: " + LANG[profile.language], status=profile.language_status,
                             basis="по тексту сообщений клиента" if profile.language_status == "inferred" else "подтверждено сотрудником", as_of=stamp))
    if profile.brevity:
        insights.append(dict(key="brevity", text="Предпочитает: " + BREV[profile.brevity], status=profile.brevity_status,
                             basis="по длине сообщений" if profile.brevity_status == "inferred" else "подтверждено сотрудником", as_of=stamp))
    solved = [f for f in facts if f["kind"] == "solution"]
    if open_n:
        step = "Есть открытых обращений: %d. Ответить по ним, не повторяя уже предложенные решения." % open_n
        if solved:
            step += " Ранее предложено решений: %d." % len(solved)
    else:
        step = None
    return dict(
        customer=dict(id=customer.pk, username=customer.username, joined=customer.date_joined),
        summary=dict(last_login=customer.last_login, last_google=last_google.created if last_google else None,
                     google_event=last_google.kind if last_google else None, tickets=tickets.count(), open=open_n),
        events=events[:80], facts=facts, insights=insights,
        next_step=dict(text=step, status="inferred", as_of=stamp) if step else None,
        note="Предположения ИИ помечены и основаны только на данных SupportDesk." if insights or facts else "Недостаточно данных")


class Suite(APIView):
    def get_permissions(self):
        view = self.request.query_params.get("view") if self.request.method == "GET" else None
        op = self.request.data.get("op") if self.request.method == "POST" and isinstance(self.request.data, dict) else None
        return [CardAccess() if (view in CARD_VIEWS or op in CARD_OPS) else ChiefOnly()]

    def get(self, request):
        view = request.query_params.get("view")
        if view == "customers":
            q = request.query_params.get("q", "")[:80]
            rows = User.objects.filter(role="user").annotate(n=Count("tickets"), open=Count("tickets", filter=~Q(tickets__status__in=suite.FINAL)))
            if q:
                rows = rows.filter(username__icontains=q)
            return Response(list(rows.order_by("-n", "username").values("id", "username", "n", "open", "last_login")[:30]))
        if view == "card":
            pk = serializers.IntegerField(min_value=1).run_validation(request.query_params.get("id"))
            return Response(card(get_object_or_404(User, pk=pk, role="user")))
        if view == "quality":
            since = timezone.now() - timedelta(days=30)
            rows = AgentAction.objects.filter(created__gte=since)
            counts = {r["outcome"]: r["n"] for r in rows.values("outcome").annotate(n=Count("pk"))}
            return Response(dict(counts=counts, blocked=list(rows.filter(outcome="blocked").order_by("-pk").values("id", "created", "summary", "ticket_id")[:20]),
                examples=list(ApprovedExample.objects.order_by("-pk").values("id", "created", "question", "answer", "article__title", "approved_by__username")[:30]),
                articles=list(Article.objects.filter(published=True).order_by("title").values("id", "title")[:100]),
                checks=["Источник существует и опубликован", "Числа ответа есть в статье", "Нет запроса пароля, кода или ключа",
                        "Нет внешних ссылок", "Длина не больше 900 символов", "Ответ не пустой"]))
        if view == "lab":
            runs = LabRun.objects.order_by("-pk")[:15]
            return Response(dict(scenarios=[dict(id=s["id"], type=s["type"], level=s["level"], persona=s["persona"], text=s["text"]) for s in suite.SCENARIOS],
                runs=[dict(id=r.pk, created=r.created, label=r.label, config=r.config, report=r.report) for r in runs]))
        if view == "studio":
            agents = []
            for a in DigitalAgent.objects.order_by("name"):
                agents.append(dict(id=a.pk, name=a.name, specialization=a.specialization, live=a.is_live,
                    active=a.active_version.number if a.active_version else None,
                    versions=[dict(number=v.number, config=v.config, created=v.created, author=v.author.username if v.author else None)
                              for v in a.versions.select_related("author").order_by("-number")[:20]]))
            return Response(dict(agents=agents, tools=[dict(id=k, title=v, dangerous=k in suite.DANGEROUS) for k, v in suite.TOOLS.items()], models=suite.MODELS,
                note="Опасные действия записываются в версию только с подтверждением владельца. Исполнитель этих действий в продукте пока не подключён."))
        raise serializers.ValidationError("Раздел не найден")

    @transaction.atomic
    def post(self, request):
        d = request.data if isinstance(request.data, dict) else {}
        op = d.get("op")
        who = request.user
        if op in ("profile_set", "profile_clear", "profile_rebuild"):
            customer = get_object_or_404(User, pk=serializers.IntegerField(min_value=1).run_validation(d.get("user")), role="user")
            profile = suite.rebuild(customer) if op == "profile_rebuild" else CustomerProfile.objects.get_or_create(user=customer)[0]
            if op != "profile_rebuild":
                field = serializers.ChoiceField(choices=["language", "brevity"]).run_validation(d.get("field"))
                if op == "profile_set":
                    allowed = suite.LANG_VALUES if hasattr(suite, "LANG_VALUES") else (["ru", "uz", "en"] if field == "language" else ["short", "detailed"])
                    value = serializers.ChoiceField(choices=allowed).run_validation(d.get("value"))
                    setattr(profile, field, value)
                    setattr(profile, field + "_status", "confirmed")
                else:
                    setattr(profile, field, "")
                    setattr(profile, field + "_status", "removed")
                profile.corrected_by = who
                profile.updated = timezone.now()
                profile.save()
                audit(who, "profile_edit", "#%d %s %s" % (customer.pk, field, op))
            return Response(card(customer))
        if op == "fact_hide":
            fact = get_object_or_404(ProfileFact.objects.select_related("profile"), pk=serializers.IntegerField(min_value=1).run_validation(d.get("id")))
            fact.hidden = True
            fact.save(update_fields=["hidden"])
            audit(who, "profile_edit", "#%d fact %d hidden" % (fact.profile.user_id, fact.pk))
            return Response(card(fact.profile.user))
        if op == "example_add":
            try:
                ex = suite.add_example(who, serializers.CharField(max_length=500).run_validation(d.get("question")),
                                       serializers.CharField(max_length=700).run_validation(d.get("answer")),
                                       serializers.IntegerField(min_value=1).run_validation(d.get("article")))
            except ValueError as e:
                raise serializers.ValidationError(str(e))
            audit(who, "example_add", "example %d" % ex.pk)
            return Response(dict(id=ex.pk), status=201)
        if op == "lab_run":
            config = dict(llm=bool(d.get("llm")), checks=bool(d.get("checks", True)))
            label = serializers.CharField(max_length=80).run_validation(d.get("label") or "Запуск")
            try:
                return Response(suite.run_lab(who, label, config, d.get("scenarios") or None))
            except ValueError as e:
                raise serializers.ValidationError(str(e))
        if op == "lab_compare":
            out = {}
            for key in ("a", "b"):
                cfg = d.get(key) or {}
                try:
                    out[key] = suite.run_lab(who, "Сравнение " + key.upper(), dict(llm=bool(cfg.get("llm")), checks=bool(cfg.get("checks", True))))
                except ValueError as e:
                    raise serializers.ValidationError(str(e))
            return Response(out)
        if op == "agent_create":
            name = serializers.CharField(max_length=60).run_validation(d.get("name"))
            if DigitalAgent.objects.filter(name=name).exists():
                raise serializers.ValidationError("Агент с таким именем уже есть")
            agent = DigitalAgent.objects.create(name=name, specialization=str(d.get("specialization", ""))[:80])
            try:
                suite.save_version(who, agent, d.get("config") or {}, bool(d.get("confirm")))
            except (ValueError, PermissionError) as e:
                raise serializers.ValidationError(str(e))
            audit(who, "agent_create", "agent %d" % agent.pk)
            return Response(dict(id=agent.pk), status=201)
        agent = get_object_or_404(DigitalAgent.objects.select_for_update(), pk=serializers.IntegerField(min_value=1).run_validation(d.get("id"))) if op and op.startswith(("agent_", "preview")) else None
        if op == "agent_version":
            try:
                v = suite.save_version(who, agent, d.get("config") or {}, bool(d.get("confirm")))
            except (ValueError, PermissionError) as e:
                raise serializers.ValidationError(str(e))
            audit(who, "agent_version", "agent %d v%d" % (agent.pk, v.number))
            return Response(dict(number=v.number))
        if op == "agent_rollback":
            v = get_object_or_404(AgentVersion, agent=agent, number=serializers.IntegerField(min_value=1).run_validation(d.get("number")))
            agent.active_version = v
            agent.save(update_fields=["active_version"])
            audit(who, "agent_rollback", "agent %d v%d" % (agent.pk, v.number))
            return Response(dict(active=v.number))
        if op == "agent_live":
            on = bool(d.get("on"))
            if on:
                if not agent.active_version:
                    raise serializers.ValidationError("У агента нет версии")
                if agent.active_version.config.get("tools") and set(agent.active_version.config["tools"]) & suite.DANGEROUS and not d.get("confirm"):
                    raise serializers.ValidationError("Подтвердите включение: в версии есть опасные действия")
                DigitalAgent.objects.exclude(pk=agent.pk).update(is_live=False)
            agent.is_live = on
            agent.save(update_fields=["is_live"])
            audit(who, "agent_live", "agent %d %s" % (agent.pk, "on" if on else "off"))
            return Response(dict(live=on))
        if op == "preview":
            version = agent.versions.filter(number=serializers.IntegerField(min_value=1).run_validation(d.get("number"))).first()
            if not version:
                raise serializers.ValidationError("Версия не найдена")
            text = serializers.CharField(max_length=300).run_validation(d.get("text"))
            if "answer_from_kb" not in version.config["tools"]:
                return Response(dict(outcome="handoff", reply="Агент без права отвечать по базе знаний передаёт вопрос человеку."))
            from .ai_service import llm_allowed
            from .meter import usage_scope
            token = llm_allowed.set(bool(d.get("llm")))
            try:
                with usage_scope("test"):
                    outcome, reply = suite.simulate(text, checks=version.config["self_check"])
            finally:
                llm_allowed.reset(token)
            return Response(dict(outcome=outcome, reply=reply, sandbox=True))
        raise serializers.ValidationError("Неизвестное действие")
