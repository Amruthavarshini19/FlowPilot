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

    if settings.email_provider == "brevo":
        _deliver_brevo(msg)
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


def _split(addresses: str | None) -> list[dict]:
    out = []
    for part in (addresses or "").split(","):
        name, addr = parseaddr(part.strip())
        if addr:
            out.append({"email": addr, **({"name": name} if name else {})})
    return out


def _deliver_brevo(msg: OutgoingEmail) -> None:
    """Send through Brevo's HTTPS API (works where SMTP ports are blocked). Raises so the task retries."""
    import httpx

    settings = get_settings()
    if not settings.brevo_api_key:
        raise RuntimeError("EMAIL_PROVIDER is brevo but BREVO_API_KEY isn't set.")
    name, addr = parseaddr(settings.mail_from)
    body: dict = {"sender": {"email": addr, "name": name or "FlowPilot"}, "to": _split(msg.to),
                  "subject": msg.subject, "textContent": msg.text}  # fmt: skip
    if msg.html:
        body["htmlContent"] = msg.html
    if msg.cc:
        body["cc"] = _split(msg.cc)
    if msg.reply_to:
        body["replyTo"] = _split(msg.reply_to)[0]
    res = httpx.post(f"{settings.brevo_api_base.rstrip('/')}/smtp/email", json=body, timeout=20,
                     headers={"api-key": settings.brevo_api_key.get_secret_value(), "accept": "application/json"})  # fmt: skip
    if res.status_code >= 400:
        raise RuntimeError(f"Brevo refused the email ({res.status_code}): {res.text[:300]}")
    log.info("Email sent via Brevo to %s: %s", msg.to, msg.subject)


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


def _esc(text: str) -> str:
    import html

    return html.escape(text, quote=True)


def button_email(
    to: str, subject: str, lines: list[str], button: str, link: str, *, extra_buttons: list[tuple[str, str]] = ()
) -> OutgoingEmail:
    """A short email with one or more link buttons (invites, approvals). Text and HTML say the same thing."""
    links = [(button, link), *extra_buttons]
    text = "\n\n".join(lines) + "\n\n" + "\n".join(f"{label}: {url}" for label, url in links) + "\n"
    buttons = "".join(
        f'<a href="{_esc(url)}" style="display:inline-block;margin:0 8px 8px 0;background:'
        f"{'#5135d5' if i == 0 else '#ffffff'};color:{'#fff' if i == 0 else '#5135d5'};border:1px solid #5135d5;"
        f'padding:11px 18px;border-radius:999px;text-decoration:none;font-weight:600">{_esc(label)}</a>'
        for i, (label, url) in enumerate(links)
    )
    body = "".join(f'<p style="white-space:pre-line">{_esc(line)}</p>' for line in lines) + f"<p>{buttons}</p>"
    return OutgoingEmail(to=to, subject=subject, text=text, html=_WRAP.format(body=body))
