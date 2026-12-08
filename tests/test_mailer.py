import os
import unittest
from unittest.mock import Mock, patch

from Backend.mailer import SMTPMailer, SMTPSettings


class SMTPMailerTests(unittest.TestCase):
    def test_confirmation_uses_starttls_and_contains_minimal_booking_details(self):
        settings = SMTPSettings(
            host="smtp.example.test", sender="clinic@example.test",
            username="demo-user", password="demo-password", starttls=True,
        )
        smtp_client = Mock()
        with patch("mailer.smtplib.SMTP") as smtp:
            smtp.return_value.__enter__.return_value = smtp_client
            SMTPMailer(settings).send_confirmation({
                "recipient": "taylor@example.test",
                "subject": "Appointment confirmation",
                "body": "Your appointment is confirmed for Thursday at 9:30 AM.",
            })
        smtp.assert_called_once()
        smtp_client.starttls.assert_called_once()
        message = smtp_client.send_message.call_args.args[0]
        self.assertEqual(message["To"], "taylor@example.test")
        self.assertIn("Thursday at 9:30 AM", message.get_content())

    def test_smtp_is_disabled_without_host_and_sender(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(SMTPSettings.from_environment())

    def test_portal_verification_mail_sends_short_lived_code(self):
        settings = SMTPSettings(host="smtp.example.test", sender="clinic@example.test")
        smtp_client = Mock()
        with patch("mailer.smtplib.SMTP") as smtp:
            smtp.return_value.__enter__.return_value = smtp_client
            SMTPMailer(settings).send_portal_verification("robin@example.test", "demo-verification-code")
        message = smtp_client.send_message.call_args.args[0]
        self.assertEqual(message["To"], "robin@example.test")
        self.assertIn("verification", message["Subject"].lower())
        self.assertIn("demo-verification-code", message.get_content())

    def test_smtp_credentials_must_be_configured_as_a_pair(self):
        with patch.dict(os.environ, {
            "SMTP_HOST": "smtp.example.test", "SMTP_FROM": "clinic@example.test",
            "SMTP_USERNAME": "user",
        }, clear=True):
            with self.assertRaises(ValueError):
                SMTPSettings.from_environment()


if __name__ == "__main__":
    unittest.main()
