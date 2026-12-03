"""Informational account emails (welcome, deactivation, suspension).

These are sent after the response (FastAPI BackgroundTasks). A delivery failure is logged but
never undoes or blocks the account action itself; verification-code emails, which the user
must receive, are handled separately in ``otp.py`` and do report failures.
"""
import logging

from ..config import settings
from .email import EmailDeliveryError, send_email

log = logging.getLogger('energiq.notifications')

# Administrators only suspend accounts for misuse, so every suspension uses the same reason.
SUSPENSION_REASON = (
    'Your account was found to be in breach of the EnergiQ acceptable use rules, for example misuse of the '
    'service or registering electricity connections (Customer IDs) that do not belong to you.'
)


def _app_link(path: str = '') -> str:
    return f"{settings.frontend_url.rstrip('/')}{path}"


def _footer() -> list[str]:
    return [
        '',
        f'Need help? Contact EnergiQ support at {settings.support_contact}.',
        '',
        '— The EnergiQ team',
    ]


def _deliver(to: str, subject: str, lines: list[str]):
    if not settings.smtp_configured:
        log.info('SMTP not configured; skipped "%s" email.', subject)
        return
    try:
        send_email(to, subject, '\n'.join(lines + _footer()))
    except EmailDeliveryError:
        log.warning('Could not deliver "%s" email.', subject)


def send_welcome(email: str, full_name: str):
    first = full_name.split()[0] if full_name.split() else 'there'
    _deliver(email, 'Welcome to EnergiQ', [
        f'Hello {first},',
        '',
        'Welcome to EnergiQ! Your account has been created.',
        '',
        'Getting started:',
        '  1. Sign in and open My Buildings.',
        '  2. Add a building with its electricity provider (LESCO or FESCO) and the Customer ID printed on its bill.',
        '  3. EnergiQ retrieves the latest bill and its 12-month history automatically. If that fails, you can upload',
        '     the bill PDF from the PITC website instead.',
        '',
        'You can then follow your bills, units and costs on the dashboard, compare buildings and try the',
        'What-If Simulator.',
        '',
        f'Sign in: {_app_link("/login")}',
        '',
        'If you did not create this account, please contact support so we can look into it.',
    ])


def send_deactivated(email: str, full_name: str):
    first = full_name.split()[0] if full_name.split() else 'there'
    _deliver(email, 'Your EnergiQ account has been deactivated', [
        f'Hello {first},',
        '',
        'Your EnergiQ account has been deactivated as you requested, and you have been signed out on all devices.',
        '',
        'Your buildings and bill history have been kept, and their Customer IDs stay reserved for your account.',
        'If you change your mind, you can restore everything by verifying this email address:',
        f'{_app_link("/restore-account")}',
        '',
        'If you did not deactivate your account, restore it using the link above and change your password.',
    ])


def send_suspended(email: str, full_name: str):
    first = full_name.split()[0] if full_name.split() else 'there'
    _deliver(email, 'Your EnergiQ account has been suspended', [
        f'Hello {first},',
        '',
        'An EnergiQ administrator has suspended your account, and you have been signed out on all devices.',
        '',
        f'Reason: {SUSPENSION_REASON}',
        '',
        'Your buildings and bill history have not been deleted. While the account is suspended you cannot sign in.',
        'If you believe this is a mistake, reply to the support address below and an administrator will review it.',
    ])


def send_suspension_lifted(email: str, full_name: str):
    first = full_name.split()[0] if full_name.split() else 'there'
    _deliver(email, 'Your EnergiQ account is active again', [
        f'Hello {first},',
        '',
        'An EnergiQ administrator has lifted the suspension on your account. You can sign in again with your existing password.',
        '',
        f'Sign in: {_app_link("/login")}',
    ])
