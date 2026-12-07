"""Informational account emails (welcome, deactivation, suspension, password changed, account restored).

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
        '  3. Choose Retrieve bill. EnergiQ opens the official PITC bill portal and shows you its picture code;',
        '     type the code and EnergiQ saves the latest bill and its 12-month history. You can also upload',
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
        "We're sorry to see you go. Your EnergiQ account has been deactivated as you requested, and you have",
        'been signed out on all devices.',
        '',
        'Thank you for using EnergiQ to keep track of your electricity bills. If you shared feedback when you left,',
        'thank you for that too; it helps us improve.',
        '',
        'Your buildings and bill history have been kept, and their Customer IDs stay reserved for your account.',
        "If you change your mind, you're always welcome back. You can restore everything by verifying this email address:",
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


def send_password_changed(email: str, full_name: str, via_reset: bool = False):
    """Security notice after a password change (Settings) or a reset (Forgot password)."""
    first = full_name.split()[0] if full_name.split() else 'there'
    how = 'reset using a code sent to this email address' if via_reset else 'changed from your account settings'
    _deliver(email, 'Your EnergiQ password was changed', [
        f'Hello {first},',
        '',
        f'The password for your EnergiQ account was just {how}. For your security, you have been signed out on all',
        'devices; sign in again with the new password.',
        '',
        f'Sign in: {_app_link("/login")}',
        '',
        'If you did not make this change, reset your password straight away and contact support:',
        f'{_app_link("/forgot-password")}',
    ])


def send_account_restored(email: str, full_name: str):
    first = full_name.split()[0] if full_name.split() else 'there'
    _deliver(email, 'Welcome back to EnergiQ', [
        f'Hello {first},',
        '',
        'Welcome back! Your EnergiQ account has been restored, together with your buildings and bill history.',
        'The new password you chose is now the only one that works, and older sign-ins on other devices have been ended.',
        '',
        f'Open EnergiQ: {_app_link("/dashboard")}',
        '',
        'If you did not restore your account, reset your password straight away and contact support:',
        f'{_app_link("/forgot-password")}',
    ])
