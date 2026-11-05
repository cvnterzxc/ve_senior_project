from unittest.mock import MagicMock

import pytest

from app.core.config import settings
from app.services import email_service


def test_local_email_mode_is_explicit_in_logs(monkeypatch, caplog):
    monkeypatch.setattr(settings, "smtp_host", None)
    email_service.send_verification_email("student@university.edu", "123456")
    assert "LOCAL DEVELOPMENT ONLY" in caplog.text


def test_smtp_delivery_uses_tls_and_does_not_log_code(monkeypatch, caplog):
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(settings, "smtp_starttls", True)
    monkeypatch.setattr(settings, "smtp_username", "sender")
    smtp = MagicMock()
    smtp.__enter__.return_value = smtp
    smtp.send_message.return_value = {}
    factory = MagicMock(return_value=smtp)
    monkeypatch.setattr(email_service.smtplib, "SMTP", factory)
    email_service.send_verification_email("student@university.edu", "123456")
    factory.assert_called_once_with("smtp.example.test", settings.smtp_port, timeout=10)
    smtp.starttls.assert_called_once()
    smtp.login.assert_called_once_with("sender", settings.smtp_password)
    message = smtp.send_message.call_args.args[0]
    assert message["To"] == "student@university.edu"
    assert "123456" in message.get_content()
    assert "123456" not in caplog.text


def test_smtp_errors_are_wrapped(monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(email_service.smtplib, "SMTP", MagicMock(side_effect=OSError("offline")))
    with pytest.raises(email_service.EmailDeliveryError):
        email_service.send_verification_email("student@university.edu", "123456")
