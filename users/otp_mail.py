import os
from html import escape

import requests
from django.utils import timezone
from .staff_security import client_ip, client_label


def send_code(request,user,address,code,when):
    when=timezone.localtime(when).strftime("%d.%m.%Y %H:%M %Z")
    name=(user.get_full_name() or user.username)[:150]
    ip=client_ip(request) or "Не определён"
    device=client_label(request)
    text=f"Здравствуйте, {name}!\nКод SupportDesk: {code}\nПопытка входа: {when}\nIP: {ip}\nУстройство: {device}\nКод действует 5 минут. Никому не сообщайте его. Если вход не ваш, сообщите администратору."
    html=f"""<!doctype html><html lang="ru"><body style="margin:0;background:#11162a;padding:28px;font:16px Arial,sans-serif;color:#f1efff">
    <div style="max-width:490px;margin:auto;background:#202949;border:1px solid #554b7d;border-radius:22px;padding:26px">
      <div style="color:#c3afff;font-weight:bold">SupportDesk</div>
      <h1 style="font-size:23px">Подтверждение личности</h1>
      <p>Здравствуйте, {escape(name)}! Используйте этот код для входа в CRM:</p>
      <div style="color:#fff;font:bold 34px monospace;letter-spacing:.22em;background:#39335f;border-radius:14px;padding:18px;text-align:center">{code}</div>
      <p>Код действует <b>5 минут</b> и только для этой попытки.</p>
      <p style="color:#d1ccea">Время: {escape(when)}<br>IP: {escape(ip)}<br>Устройство: {escape(device)}</p>
      <p>Никому не сообщайте код. Если это не вы, не вводите его и сообщите администратору.</p>
    </div></body></html>"""
    result=requests.post("https://api.resend.com/emails",headers={"Authorization":"Bearer "+os.environ["RESEND_API_KEY"]},
        json={"from":os.environ["RESEND_FROM"],"to":[address.strip().casefold()],"subject":"SupportDesk — код подтверждения","text":text,"html":html},timeout=(3,7),allow_redirects=False)
    if not 200<=result.status_code<300:
        raise requests.RequestException("Mail not accepted")
