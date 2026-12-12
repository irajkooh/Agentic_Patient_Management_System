"""SMTP confirmation sender. No message is sent unless SMTP is explicitly configured."""
from __future__ import annotations

import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage


@dataclass(frozen=True)
class SMTPSettings:
    host: str
    sender: str
    port: int = 587
    username: str = ""
    password: str = ""
    starttls: bool = True
    timeout_seconds: float = 10.0

    @classmethod
    def from_environment(cls) -> "SMTPSettings | None":
        host = os.environ.get("SMTP_HOST", "").strip()
        sender = os.environ.get("SMTP_FROM", "").strip()
        if not host or not sender:
            return None
        username = os.environ.get("SMTP_USERNAME", "").strip()
        password = os.environ.get("SMTP_PASSWORD", "")
        if bool(username) != bool(password):
            raise ValueError("Set both SMTP_USERNAME and SMTP_PASSWORD, or neither.")
        return cls(
            host=host,
            sender=sender,
            port=int(os.environ.get("SMTP_PORT", "587")),
            username=username,
            password=password,
            starttls=os.environ.get("SMTP_STARTTLS", "true").strip().lower() not in {"0", "false", "no"},
            timeout_seconds=float(os.environ.get("SMTP_TIMEOUT_SECONDS", "10")),
        )


class SMTPMailer:
    def __init__(self, settings: SMTPSettings):
        self.settings = settings

    def send_confirmation(self, confirmation: dict) -> None:
        message = EmailMessage()
        message["From"] = self.settings.sender
        message["To"] = confirmation["recipient"]
        message["Subject"] = confirmation["subject"]
        message.set_content(confirmation["body"])

        self._send_message(message)

    def send_portal_verification(self, recipient: str, code: str) -> None:
        message = EmailMessage()
        message["From"] = self.settings.sender
        message["To"] = recipient
        message["Subject"] = "Patient portal access verification — Clinic Desk Demo"
        message.set_content(
            "Use this one-time verification code to connect your patient portal account: "
            f"{code}\n\nThe code expires in 15 minutes. If you did not request this, ignore this message."
        )
        self._send_message(message)

    def send_patient_password_reset(self, recipient: str, code: str) -> None:
        message = EmailMessage()
        message["From"] = self.settings.sender
        message["To"] = recipient
        message["Subject"] = "Patient portal password reset — Clinic Desk Demo"
        message.set_content(
            "Use this one-time code to reset your patient portal password: "
            f"{code}\n\nThe code expires in 30 minutes. If you did not request this, ignore this message."
        )
        self._send_message(message)

    def _send_message(self, message: EmailMessage) -> None:
        if self.settings.starttls:
            with smtplib.SMTP(self.settings.host, self.settings.port, timeout=self.settings.timeout_seconds) as client:
                client.ehlo()
                client.starttls(context=ssl.create_default_context())
                client.ehlo()
                if self.settings.username:
                    client.login(self.settings.username, self.settings.password)
                client.send_message(message)
        else:
            with smtplib.SMTP_SSL(
                self.settings.host, self.settings.port, timeout=self.settings.timeout_seconds,
                context=ssl.create_default_context(),
            ) as client:
                if self.settings.username:
                    client.login(self.settings.username, self.settings.password)
                client.send_message(message)
