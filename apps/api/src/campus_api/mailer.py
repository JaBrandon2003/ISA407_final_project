"""SMTP 邮件发送：注册验证码。"""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

from campus_api.config import settings


class MailNotConfigured(RuntimeError):
    """SMTP 账号或授权码未配置。"""


def smtp_configured() -> bool:
    return bool(settings.smtp_user and settings.smtp_password)


def send_verification_email(to: str, code: str, ttl_minutes: int) -> None:
    if not smtp_configured():
        raise MailNotConfigured("SMTP_USER / SMTP_PASSWORD 未配置")

    msg = EmailMessage()
    msg["Subject"] = f"校园助手注册验证码：{code}"
    msg["From"] = formataddr((settings.smtp_sender_name, settings.smtp_user))
    msg["To"] = to
    msg.set_content(
        f"你的注册验证码是：{code}\n\n"
        f"该验证码 {ttl_minutes} 分钟内有效，仅用于注册校园助手账号，请勿转发给他人。\n"
        "如果这不是你本人的操作，请忽略本邮件。"
    )
    msg.add_alternative(
        f"""\
<html>
  <body style="font-family: -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif; color: #1f2328;">
    <p>你的注册验证码是：</p>
    <p style="font-size: 28px; font-weight: 700; letter-spacing: 6px; color: #2563eb;">{code}</p>
    <p style="color: #57606a;">该验证码 {ttl_minutes} 分钟内有效，仅用于注册校园助手账号，请勿转发给他人。</p>
    <p style="color: #8b949e; font-size: 12px;">如果这不是你本人的操作，请忽略本邮件。</p>
  </body>
</html>""",
        subtype="html",
    )

    context = ssl.create_default_context()
    with smtplib.SMTP_SSL(
        settings.smtp_host, settings.smtp_port, context=context, timeout=20
    ) as server:
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)
