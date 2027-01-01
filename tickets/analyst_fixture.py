"""Synthetic CRM data for the AI analyst tests. Fictional people only; never real clients."""
from datetime import timedelta

from django.utils import timezone

from users.models import User
from .models import Category, Comment, DeskCase, DeskEvent, Operator, Policy, Ticket


def stamp(ticket, when):
    Ticket.objects.filter(pk=ticket.pk).update(created_at=when)


def say(ticket, author, text, when, **extra):
    row = ticket.comments.create(author=author, text=text, **extra)
    Comment.objects.filter(pk=row.pk).update(created_at=when)
    row.refresh_from_db()
    return row


def build():
    """Owner, two employees, an analyst and customer Sergey Ivanov with a badly handled complaint."""
    world = type("World", (), {})()
    world.owner = User.objects.create_user(username="owner_anna", first_name="Анна", last_name="Владелец", role="manager")
    world.alina = User.objects.create_user(username="alina", first_name="Алина", last_name="Сотрудник", role="manager")
    world.bobur = User.objects.create_user(username="bobur", first_name="Бобур", last_name="Коллега", role="manager")
    world.analyst = User.objects.create_user(username="analyst_dina", first_name="Дина", role="manager")
    for person in (world.alina, world.bobur):
        Operator.objects.create(user=person)
    Operator.objects.create(user=world.analyst, analytics=True)
    Policy.objects.create(pk=1, chief=world.owner)
    world.sergey = User.objects.create_user(username="sergey_ivanov", first_name="Сергей", last_name="Иванов", email="sergey.secret@example.test")
    world.category = Category.objects.create(name="Доставка")
    base = timezone.now() - timedelta(days=3)
    world.base = base
    t = Ticket.objects.create(author=world.sergey, title="Не пришёл заказ", description="Заказ не доставлен 4 дня", text="Заказ не доставлен",
                              category=world.category, priority=2, status="closed")
    stamp(t, base)
    DeskCase.objects.create(ticket=t, assignee=world.alina)
    world.ticket = t
    world.m1 = say(t, world.sergey, "Здравствуйте, заказ четвёртый день не приходит, сколько можно ждать?", base, tone=4)
    world.m2 = say(t, world.alina, "Проверяем.", base + timedelta(hours=3, minutes=10))
    world.m3 = say(t, world.sergey, "Что значит проверяем? Мне нужна конкретная дата доставки.", base + timedelta(hours=3, minutes=15))
    world.m4 = say(t, world.alina, "Ожидайте.", base + timedelta(hours=3, minutes=20))
    world.m5 = say(t, world.sergey, "Уже второй раз пишу, это безобразие. Верните деньги.", base + timedelta(hours=23))
    world.m6 = say(t, world.alina, "Оформите возврат сами на сайте.", base + timedelta(hours=29, minutes=40))
    world.m7 = say(t, world.sergey, "Вы не отвечали шесть часов! Мой пароль: hunter2, карта 4111 1111 1111 1111, звоните +998 90 123 45 67. Я подам жалобу.",
                   base + timedelta(hours=29, minutes=45), tone=5)
    event = DeskEvent.objects.create(actor=world.alina, ticket=t, kind="resolved", detail="closed")
    DeskEvent.objects.filter(pk=event.pk).update(created=base + timedelta(hours=29, minutes=50))
    return world


def second_sergey():
    other = User.objects.create_user(username="sergey_petrov", first_name="Сергей", last_name="Петров")
    t = Ticket.objects.create(author=other, title="Вопрос по тарифу", description="Цена", text="Цена", category=Category.objects.first())
    DeskCase.objects.create(ticket=t, assignee=User.objects.get(username="alina"))
    say(t, other, "Сколько стоит тариф?", timezone.now() - timedelta(days=1))
    return other, t
