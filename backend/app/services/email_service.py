"""EmailService: outgoing mail (EmailService lifeline in UC-01).

Without SMTP configuration, codes go to the server log for local development.
"""

import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings

log = logging.getLogger("nrt.email")


class EmailDeliveryError(RuntimeError):
    pass


def send_verification_email(email: str, code: str) -> None:
    if not settings.smtp_host:
        log.warning("LOCAL DEVELOPMENT ONLY - verification code for %s: %s", email, code)
        return
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = email
    message["Subject"] = "Your nrt verification code"
    message.set_content(
        f"Your code is {code}. It expires in {settings.verification_code_ttl_minutes} minutes."
    )
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            if settings.smtp_starttls:
                smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password)
            if smtp.send_message(message):
                raise EmailDeliveryError("Recipient refused")
    except (OSError, smtplib.SMTPException) as exc:
        raise EmailDeliveryError("Could not send verification email") from exc
