"""SMTP email delivery configured entirely from environment variables."""
import logging
from email.message import EmailMessage
from smtplib import SMTP, SMTPException

from ..config import settings

log = logging.getLogger('energiq.email')


class EmailDeliveryError(Exception):
    """Raised when an email could not be handed to the SMTP server."""


class EmailNotConfigured(EmailDeliveryError):
    pass


def send_email(to: str, subject: str, text: str) -> None:
    if not settings.smtp_configured:
        raise EmailNotConfigured('SMTP is not configured.')
    message = build_message(to, subject, text)
    try:
        with SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls()
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(message)
    except (SMTPException, OSError) as exc:
        # Never log the message body: it contains the one-time code.
        log.error('SMTP delivery failed (%s): %s', type(exc).__name__, str(exc)[:200])
        raise EmailDeliveryError('Email delivery failed.') from exc


def build_message(to: str, subject: str, text: str) -> EmailMessage:
    message = EmailMessage()
    message['Subject'] = subject
    message['From'] = f'EnergiQ <{settings.smtp_from_email}>'
    message['To'] = to
    # Replies go to customer support rather than the sending mailbox.
    support = [a for a in settings.support_contacts if a and a.lower() != settings.smtp_from_email.lower()]
    if support:
        message['Reply-To'] = ', '.join(support)
    message.set_content(text)
    return message


def otp_email_text(purpose_label: str, otp: str, minutes: int, link: str | None = None) -> str:
    lines = [
        'Hello,',
        '',
        f'Your EnergiQ {purpose_label} code is: {otp}',
        '',
        f'The code expires in {minutes} minutes and can be used once.',
    ]
    if link:
        lines += ['', f'Continue here: {link}']
    lines += [
        '',
        'If you did not request this, you can ignore this email. Your account has not been changed.',
        '',
        '— EnergiQ',
    ]
    return '\n'.join(lines)
