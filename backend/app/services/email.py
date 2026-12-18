"""Outgoing email.

The API never talks to SMTP directly: it queues a Celery task, so a slow or failing
mail server can't hold up a request, and failed sends are retried.
In tests, messages are kept in `outbox` instead of being sent.
"""

import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, parseaddr

from app.core.config import get_settings

log = logging.getLogger(__name__)


@dataclass
class OutgoingEmail:
    to: str
    subject: str
    text: str
    html: str | None = None
    cc: str | None = None
    reply_to: str | None = None


outbox: list[OutgoingEmail] = []


def deliver(msg: OutgoingEmail) -> None:
    """Send one email now. Called from the worker task."""
    settings = get_settings()
    if settings.environment == "test":
        outbox.append(msg)
        return

    em = EmailMessage()
    name, addr = parseaddr(settings.mail_from)
    em["From"] = formataddr((name, addr))
    em["To"] = msg.to
    if msg.cc:
        em["Cc"] = msg.cc
    if msg.reply_to:
        em["Reply-To"] = msg.reply_to
    em["Subject"] = msg.subject
    em.set_content(msg.text)
    if msg.html:
        em.add_alternative(msg.html, subtype="html")

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        if settings.smtp_use_tls:
            smtp.starttls()
        if settings.smtp_user and settings.smtp_password:
            # Gmail shows App Passwords in groups of four; the spaces are not part of it.
            smtp.login(settings.smtp_user, settings.smtp_password.get_secret_value().replace(" ", ""))
        smtp.send_message(em)
    log.info("Email sent to %s: %s", msg.to, msg.subject)


def queue(msg: OutgoingEmail) -> None:
    from app.worker.tasks import send_email

    send_email.delay(msg.to, msg.subject, msg.text, msg.html)


# ---- Templates ---------------------------------------------------------------

_WRAP = """<div style="font-family:Inter,Arial,sans-serif;max-width:480px;margin:auto;padding:24px;color:#1b1d29">
<p style="font-size:18px;font-weight:600;margin:0 0 16px">FlowPilot</p>{body}
<p style="color:#6b7080;font-size:12px;margin-top:32px">
If you didn't ask for this, you can ignore this email.</p></div>"""


def verification_code_email(to: str, name: str, code: str) -> OutgoingEmail:
    first = name.split()[0] if name else "there"
    return OutgoingEmail(
        to=to,
        subject=f"{code} is your FlowPilot verification code",
        text=f"Hi {first},\n\nYour FlowPilot verification code is {code}.\nIt expires in 10 minutes.\n",
        html=_WRAP.format(
            body=f"<p>Hi {first},</p><p>Your verification code is</p>"
            f'<p style="font-size:32px;letter-spacing:8px;font-weight:700;margin:8px 0">{code}</p>'
            "<p>It expires in 10 minutes.</p>"
        ),
    )


def password_reset_email(to: str, name: str, link: str) -> OutgoingEmail:
    first = name.split()[0] if name else "there"
    return OutgoingEmail(
        to=to,
        subject="Reset your FlowPilot password",
        text=f"Hi {first},\n\nReset your password with this link (valid for 1 hour):\n{link}\n",
        html=_WRAP.format(
            body=f"<p>Hi {first},</p><p>Use the button below to choose a new password. "
            "The link is valid for 1 hour.</p>"
            f'<p><a href="{link}" style="display:inline-block;background:#5135d5;color:#fff;padding:12px 18px;'
            'border-radius:999px;text-decoration:none;font-weight:600">Reset password</a></p>'
        ),
    )
