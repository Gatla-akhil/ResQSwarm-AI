from abc import ABC, abstractmethod
from datetime import datetime, timezone
from email.message import EmailMessage
import smtplib
from typing import Any, Dict
import httpx
from app.core.config import get_settings

settings = get_settings()


class NotificationChannel(ABC):
    @abstractmethod
    async def send(self, recipient: str, subject: str, body: str, metadata: Dict[str, Any]) -> Dict[str, Any]:
        pass


class ConsoleEmailChannel(NotificationChannel):
    async def send(self, recipient: str, subject: str, body: str, metadata: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "channel": "EMAIL_LOG",
            "recipient": recipient,
            "subject": subject,
            "status": "LOGGED",
            "sent_at": datetime.now(timezone.utc).isoformat(),
        }


class SMTPEmailChannel(NotificationChannel):
    async def send(self, recipient: str, subject: str, body: str, metadata: Dict[str, Any]) -> Dict[str, Any]:
        if not settings.SMTP_HOST:
            raise RuntimeError("SMTP_HOST not configured")
        msg = EmailMessage()
        msg["From"] = settings.SMTP_FROM
        msg["To"] = recipient
        msg["Subject"] = subject
        msg.set_content(body)
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                server.starttls()
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(msg)
        return {
            "channel": "SMTP",
            "recipient": recipient,
            "subject": subject,
            "status": "SENT",
            "sent_at": datetime.now(timezone.utc).isoformat(),
        }


class ConsoleSMSChannel(NotificationChannel):
    async def send(self, recipient: str, subject: str, body: str, metadata: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "channel": "SMS_LOG",
            "recipient": recipient,
            "status": "LOGGED",
            "sent_at": datetime.now(timezone.utc).isoformat(),
        }


class TwilioSMSChannel(NotificationChannel):
    async def send(self, recipient: str, subject: str, body: str, metadata: Dict[str, Any]) -> Dict[str, Any]:
        if not (settings.TWILIO_ACCOUNT_SID and settings.TWILIO_AUTH_TOKEN and settings.TWILIO_FROM_NUMBER):
            raise RuntimeError("Twilio credentials are not configured")
        url = f"https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_ACCOUNT_SID}/Messages.json"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                url,
                auth=(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN),
                data={"From": settings.TWILIO_FROM_NUMBER, "To": recipient, "Body": body[:1500]},
            )
            resp.raise_for_status()
        return {
            "channel": "TWILIO_SMS",
            "recipient": recipient,
            "status": "SENT",
            "sent_at": datetime.now(timezone.utc).isoformat(),
        }


def get_email_channel() -> NotificationChannel:
    if settings.EMAIL_PROVIDER.lower() == "smtp" and settings.SMTP_HOST:
        return SMTPEmailChannel()
    return ConsoleEmailChannel()


def get_sms_channel() -> NotificationChannel:
    if settings.SMS_PROVIDER.lower() == "twilio" and settings.TWILIO_ACCOUNT_SID:
        return TwilioSMSChannel()
    return ConsoleSMSChannel()
