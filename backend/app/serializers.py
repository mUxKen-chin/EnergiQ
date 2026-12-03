"""JSON shapes returned by the API (kept in one place so the frontend contract is consistent)."""
from .constants import RECORD_BILL
from .models import Bill, Building, User


def iso(value):
    return value.isoformat() if value is not None else None


def num(value):
    return float(value) if value is not None else None


def user_payload(user: User) -> dict:
    return {'id': user.id, 'full_name': user.full_name, 'email': user.email, 'role': user.role.lower(),
            'status': user.status, 'created_at': iso(user.created_at)}


def bill_payload(bill: Bill, latest_month=None) -> dict:
    return {
        'id': bill.id,
        'building_id': bill.building_id,
        'period': bill.billing_month.strftime('%Y-%m'),
        'month': bill.billing_month.strftime('%b %Y'),
        'record_type': bill.record_type,
        'units': bill.units_consumed,
        'current_bill': num(bill.current_bill_amount),
        'amount': num(bill.payable_amount),
        'amount_after_due': num(bill.amount_after_due),
        'due_date': iso(bill.due_date),
        'retrieval_method': bill.retrieval_method,
        # PITC only publishes each connection's current bill, so only the latest full bill can be
        # downloaded as the original provider document.
        'downloadable': bill.record_type == RECORD_BILL and latest_month is not None and bill.billing_month == latest_month,
        'updated_at': iso(bill.updated_at),
    }


def latest_bill_month(building: Building):
    months = [b.billing_month for b in building.bills if b.record_type == RECORD_BILL]
    return max(months) if months else None


def building_payload(building: Building) -> dict:
    latest = latest_bill_month(building)
    bills = sorted(building.bills, key=lambda b: b.billing_month, reverse=True)
    return {
        'id': building.id,
        'name': building.building_name,
        'customer_id': building.customer_id,
        'provider': building.provider,
        'city': building.city,
        'status': building.status,
        'retrieval': {'status': building.retrieval_status, 'message': building.retrieval_message,
                      'updated_at': iso(building.retrieval_updated_at)},
        'created_at': iso(building.created_at),
        'bills': [bill_payload(b, latest) for b in bills],
    }
