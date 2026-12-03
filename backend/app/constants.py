"""Domain constants shared by validation, retrieval and the API."""

# Customer ID formats were verified against real LESCO and FESCO bills:
# LESCO Customer IDs have 7 digits and FESCO Customer IDs have 10 digits.
PROVIDERS: dict[str, dict] = {
    'LESCO': {
        'name': 'Lahore Electric Supply Company',
        'url': 'https://bill.pitc.com.pk/lescobill',
        'customer_id_length': 7,
        'markers': ('LESCO', 'LAHORE ELECTRIC'),
    },
    'FESCO': {
        'name': 'Faisalabad Electric Supply Company',
        'url': 'https://bill.pitc.com.pk/fescobill',
        'customer_id_length': 10,
        'markers': ('FESCO', 'FAISALABAD ELECTRIC'),
    },
}

# Account lifecycle
ACCOUNT_ACTIVE = 'ACTIVE'
ACCOUNT_INACTIVE = 'INACTIVE'        # suspended by an administrator; only an administrator can lift it
ACCOUNT_DEACTIVATED = 'DEACTIVATED'  # deactivated by the owner; only the owner can restore it (email OTP)

# OTP purposes are kept separate so a code issued for one flow can never be used for another.
OTP_PASSWORD_RESET = 'PASSWORD_RESET'
OTP_ACCOUNT_RESTORE = 'ACCOUNT_RESTORE'

# Bill records
RECORD_BILL = 'BILL'        # full bill extracted from a provider PDF
RECORD_HISTORY = 'HISTORY'  # row taken from the 12-month history table printed on a bill
METHOD_AUTOMATIC = 'AUTOMATIC'
METHOD_PDF_UPLOAD = 'PDF_UPLOAD'

# Building retrieval state
RETRIEVAL_PENDING = 'PENDING'
RETRIEVAL_RUNNING = 'RUNNING'
RETRIEVAL_SUCCESS = 'SUCCESS'
RETRIEVAL_FAILED = 'FAILED'
RETRIEVAL_IN_PROGRESS = (RETRIEVAL_PENDING, RETRIEVAL_RUNNING)


def mask_customer_id(customer_id: str) -> str:
    """Show only the last four digits of a Customer ID."""
    if not customer_id:
        return ''
    return '•' * max(len(customer_id) - 4, 0) + customer_id[-4:]
