"""Read-only aggregation over ModelCall. Only provider-reported numbers are summed; unknown stays unknown."""
from datetime import datetime, time as dtime, timedelta, timezone as tz
from django.db.models import Count, Sum, Avg, Q
from django.db.models.functions import TruncDate
from django.utils import timezone
from .models import ModelCall
from .meter import operation

PRICING_SOURCE = "https://developers.cloudflare.com/workers-ai/platform/pricing/"
PRICING_CHECKED = "2026-12-31"
NEURON_USD = 0.011 / 1000
FREE_NEURONS_DAY = 10000
# Per 1M tokens, as published by Cloudflare. Models missing here are never priced.
TARIFF = {
    "@cf/google/gemma-4-26b-a4b-it": {"in_neurons": 9091, "out_neurons": 27273, "in_usd": 0.100, "out_usd": 0.300},
}


def estimate(model, given, made):
    rate = TARIFF.get(model)
    if not rate or given is None or made is None:
        return None
    neurons = given / 1e6 * rate["in_neurons"] + made / 1e6 * rate["out_neurons"]
    usd = given / 1e6 * rate["in_usd"] + made / 1e6 * rate["out_usd"]
    return neurons, usd


def totals(rows):
    """rows: queryset of provider calls (cached=False)."""
    base = rows.aggregate(
        requests=Count("pk"), ok=Count("pk", filter=Q(status="ok")),
        errors=Count("pk", filter=~Q(status="ok")), limit_errors=Count("pk", filter=Q(status="limit")),
        input=Sum("input_tokens"), output=Sum("output_tokens"), total=Sum("tokens"),
        reported=Count("pk", filter=Q(tokens__isnull=False)), ms=Avg("elapsed"))
    neurons = usd = 0.0
    priced = 0
    for r in rows.filter(input_tokens__isnull=False, output_tokens__isnull=False).values("model").annotate(
            i=Sum("input_tokens"), o=Sum("output_tokens"), n=Count("pk")):
        cost = estimate(r["model"], r["i"], r["o"])
        if cost:
            neurons += cost[0]
            usd += cost[1]
            priced += r["n"]
    base["unknown_token_calls"] = base["requests"] - base["reported"]
    base["priced_calls"] = priced
    base["unpriced_calls"] = base["requests"] - priced
    base["neurons_est"] = round(neurons, 2) if priced else None
    base["usd_est"] = round(usd, 6) if priced else None
    base["ms"] = round(base["ms"]) if base["ms"] is not None else None
    return base


def period(params_from, params_to, days, now=None):
    now = now or timezone.now()
    if params_from and params_to:
        start = datetime.combine(params_from, dtime.min, tzinfo=tz.utc)
        end = datetime.combine(params_to, dtime.min, tzinfo=tz.utc) + timedelta(days=1)
    else:
        end = now
        start = now - timedelta(days=days)
    return start, end


def build(start, end, env="production", now=None, limit=100):
    now = now or timezone.now()
    provider_calls = ModelCall.objects.filter(cached=False)
    live = provider_calls.filter(environment="production")
    day0 = now.astimezone(tz.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    windows = {
        "today": totals(live.filter(created__gte=day0)),
        "week": totals(live.filter(created__gte=now - timedelta(days=7))),
        "month": totals(live.filter(created__gte=now - timedelta(days=30))),
    }
    chosen = provider_calls.filter(environment=env, created__gte=start, created__lt=end)
    per_day = {}
    for r in chosen.annotate(day=TruncDate("created", tzinfo=tz.utc)).filter(
            input_tokens__isnull=False, output_tokens__isnull=False).values("day", "model").annotate(
            i=Sum("input_tokens"), o=Sum("output_tokens")):
        cost = estimate(r["model"], r["i"], r["o"])
        if cost:
            per_day[r["day"]] = per_day.get(r["day"], 0) + cost[0]
    daily = []
    for d in chosen.annotate(day=TruncDate("created", tzinfo=tz.utc)).values("day").order_by("day").annotate(
            requests=Count("pk"), errors=Count("pk", filter=~Q(status="ok")),
            input=Sum("input_tokens"), output=Sum("output_tokens"), total=Sum("tokens"),
            reported=Count("pk", filter=Q(tokens__isnull=False))):
        daily.append(dict(day=d["day"].isoformat(), requests=d["requests"], errors=d["errors"], input=d["input"],
                          output=d["output"], total=d["total"], unknown=d["requests"] - d["reported"],
                          neurons_est=round(per_day[d["day"]], 2) if d["day"] in per_day else None))
    models = []
    for r in chosen.values("provider", "model").order_by("provider", "model").annotate(
            requests=Count("pk"), errors=Count("pk", filter=~Q(status="ok")), input=Sum("input_tokens"),
            output=Sum("output_tokens"), total=Sum("tokens")):
        cost = estimate(r["model"], r["input"], r["output"])
        models.append(dict(r, neurons_est=round(cost[0], 2) if cost else None))
    operations = {}
    for r in chosen.values("feature").annotate(requests=Count("pk"), errors=Count("pk", filter=~Q(status="ok")),
                                                total=Sum("tokens"), reported=Count("pk", filter=Q(tokens__isnull=False))):
        label = operation(r["feature"], env)
        item = operations.setdefault(label, dict(operation=label, requests=0, errors=0, total=None, unknown=0))
        item["requests"] += r["requests"]
        item["errors"] += r["errors"]
        item["unknown"] += r["requests"] - r["reported"]
        if r["total"] is not None:
            item["total"] = (item["total"] or 0) + r["total"]
    calls = [dict(created=c.created, provider=c.provider, model=c.model, request_id=c.request_id,
                  operation=operation(c.feature, c.environment), feature=c.feature, input_tokens=c.input_tokens,
                  output_tokens=c.output_tokens, total_tokens=c.tokens, status=c.status, http_status=c.http_status,
                  elapsed_ms=c.elapsed, environment=c.environment)
             for c in chosen.order_by("-created", "-pk")[:limit]]
    today = windows["today"]
    resets = day0 + timedelta(days=1)
    quota = dict(
        provider_reports_balance=False,
        message="Провайдер не предоставляет текущий остаток через используемый ключ: показан только расход вызовов SupportDesk.",
        unit="neurons", free_daily=FREE_NEURONS_DAY, resets_at=resets, basis=PRICING_SOURCE, checked=PRICING_CHECKED,
        estimated_used_today=today["neurons_est"],
        estimated_remaining_today=(max(FREE_NEURONS_DAY - today["neurons_est"], 0) if today["neurons_est"] is not None else None),
        incomplete=today["unpriced_calls"] > 0,
        note="Расчёт учитывает только запросы этого приложения. Другие запросы аккаунта в нём не видны.")
    return dict(
        generated_at=now, quota=quota, period=dict(start=start, end=end, environment=env), windows=windows,
        selected=totals(chosen), cache_hits=ModelCall.objects.filter(cached=True, environment=env, created__gte=start, created__lt=end).count(),
        test=totals(provider_calls.filter(environment="test", created__gte=start, created__lt=end)),
        daily=daily, models=models, operations=sorted(operations.values(), key=lambda x: x["operation"]), calls=calls,
        pricing=dict(unit="neurons", neuron_usd=NEURON_USD, source=PRICING_SOURCE, checked=PRICING_CHECKED, estimate=True,
                     currency="USD", models={k: v for k, v in TARIFF.items()}))
