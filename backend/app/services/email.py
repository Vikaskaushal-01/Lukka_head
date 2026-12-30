"""Plain-text email over SMTP, which every provider offers (Resend, SES, Postmark, Gmail...)."""

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings
from app.core.security import create_email_token
from app.models import User

log = logging.getLogger(__name__)


def is_configured() -> bool:
    return bool(settings.smtp_host and settings.email_from)


def available() -> bool:
    """Outside production, emails are written to the log when SMTP is not set up."""
    return is_configured() or not settings.is_production


def _deliver(message: EmailMessage) -> None:
    context = ssl.create_default_context()
    if settings.smtp_port == 465:
        smtp = smtplib.SMTP_SSL(settings.smtp_host, 465, timeout=15, context=context)
    else:
        smtp = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
    with smtp:
        if settings.smtp_port != 465 and settings.smtp_starttls:
            smtp.starttls(context=context)
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password or "")
        smtp.send_message(message)


async def send(to: str, subject: str, text: str) -> None:
    """Runs in the background, so it logs failures instead of raising."""
    if not is_configured():
        if not settings.is_production:
            log.info("Email to %s (SMTP not set up)\n%s\n\n%s", to, subject, text)
        return
    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    try:
        await asyncio.to_thread(_deliver, message)
    except (OSError, smtplib.SMTPException):
        log.exception("Could not send email %r", subject)


# Tokens go in the URL fragment, which browsers never send to a server or leak as a referrer.


async def send_password_reset(user: User) -> None:
    link = f"{settings.public_url}/reset#{create_email_token(user, 'reset')}"
    await send(
        user.email,
        "Reset your DevNex password",
        f"Hi {user.display_name},\n\nChoose a new password here:\n{link}\n\n"
        "The link works once, for 30 minutes. If you didn't ask for this, ignore this email.",
    )


async def send_verification(user: User) -> None:
    link = f"{settings.public_url}/verify#{create_email_token(user, 'verify')}"
    await send(
        user.email,
        "Confirm your email for DevNex",
        f"Hi {user.display_name},\n\nConfirm this is your address:\n{link}\n\n"
        "The link works for 3 days. If you didn't sign up, ignore this email.",
    )
