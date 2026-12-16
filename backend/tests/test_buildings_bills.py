"""Buildings, retrieval, upload, extraction, bill history, Module 4 (download) and isolation."""
from datetime import date
from decimal import Decimal

import pytest

from app import models
from app.services.bills import ExtractedBill, ExtractionError, ProviderError, extract_bill
from app.services.ingestion import store_extracted_bill
from conftest import (FESCO_ID, FESCO_PDF, LESCO_ID, LESCO_PDF, PASSWORD, add_building, db_session, make_client,
                      needs_samples, register)


# ----------------------------------------------------------------- extraction

@needs_samples
def test_extract_lesco_bill():
    bill = extract_bill(LESCO_PDF.read_bytes(), 'LESCO', LESCO_ID)
    assert (bill.billing_month, bill.units_consumed, bill.current_bill_amount, bill.payable_amount) == \
           (date(2026, 10, 1), 264, Decimal('12462'), Decimal('13139'))
    assert bill.amount_after_due == Decimal('13661') and bill.due_date == date(2026, 11, 12)
    assert len(bill.history) == 12
    assert bill.history[0] == {'billing_month': date(2025, 10, 1), 'units_consumed': 239, 'payable_amount': Decimal('9874')}
    assert bill.history[-1] == {'billing_month': date(2026, 9, 1), 'units_consumed': 476, 'payable_amount': Decimal('26559')}


@needs_samples
def test_extract_fesco_bill():
    bill = extract_bill(FESCO_PDF.read_bytes(), 'FESCO', FESCO_ID)
    assert (bill.billing_month, bill.units_consumed, bill.current_bill_amount, bill.payable_amount) == \
           (date(2026, 10, 1), 194, Decimal('8640'), Decimal('8961'))
    assert bill.amount_after_due == Decimal('9323') and bill.due_date == date(2026, 11, 2)
    assert [h['billing_month'].month for h in bill.history] == [10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8, 9]


@needs_samples
@pytest.mark.parametrize('provider, customer_id, code', [
    ('LESCO', FESCO_ID, 'PROVIDER_MISMATCH'),
    ('FESCO', '1130556585', 'CUSTOMER_MISMATCH'),
])
def test_extraction_rejects_wrong_bill(provider, customer_id, code):
    with pytest.raises(ExtractionError) as err:
        extract_bill(FESCO_PDF.read_bytes(), provider, customer_id)
    assert err.value.code == code


def test_extraction_rejects_non_pdf_and_corrupted():
    with pytest.raises(ExtractionError) as err:
        extract_bill(b'hello', 'LESCO', '1234567')
    assert err.value.code == 'INVALID_PDF'
    with pytest.raises(ExtractionError) as err:
        extract_bill(b'%PDF-1.4\n garbage garbage', 'LESCO', '1234567')
    assert err.value.code == 'INVALID_PDF'


# ----------------------------------------------------------------- buildings

def test_customer_id_validation(client):
    register(client)
    lesco_11 = client.post('/api/buildings', json={'building_name': 'H', 'customer_id': '12345678901', 'provider': 'LESCO'})
    assert lesco_11.status_code == 422 and '7 digits' in lesco_11.json()['detail']['message']
    fesco_7 = client.post('/api/buildings', json={'building_name': 'H', 'customer_id': '1234567', 'provider': 'FESCO'})
    assert fesco_7.status_code == 422 and '10 digits' in fesco_7.json()['detail']['message']
    letters = client.post('/api/buildings', json={'building_name': 'H', 'customer_id': '12a4567', 'provider': 'LESCO'})
    assert letters.status_code == 422
    assert client.post('/api/buildings', json={'building_name': 'H', 'customer_id': '1234567', 'provider': 'MEPCO'}).status_code == 422


@needs_samples
def test_registration_triggers_retrieval_and_stores_history(client, portal):
    register(client)
    r = add_building(client, 'LESCO', name='Shop')
    assert r.status_code == 201
    b = client.get(f"/api/buildings/{r.json()['id']}").json()
    assert b['retrieval']['status'] == 'SUCCESS' and portal.calls == 1
    bills = b['bills']
    assert len(bills) == 13 and [x['period'] for x in bills] == sorted([x['period'] for x in bills], reverse=True)
    latest = bills[0]
    assert (latest['month'], latest['amount'], latest['units'], latest['record_type'], latest['downloadable']) == \
           ('Oct 2026', 13139.0, 264, 'BILL', True)
    assert all(x['record_type'] == 'HISTORY' and not x['downloadable'] for x in bills[1:])
    assert latest['retrieval_method'] == 'AUTOMATIC'


def test_registration_succeeds_when_retrieval_fails(client, portal):
    register(client)
    portal.error = ProviderError('The FESCO bill portal took too long to respond.', 'PORTAL_TIMEOUT', retryable=True)
    r = add_building(client, 'FESCO', customer_id='9999999999')
    assert r.status_code == 201
    b = client.get(f"/api/buildings/{r.json()['id']}").json()
    assert b['retrieval']['status'] == 'FAILED' and 'too long' in b['retrieval']['message']
    assert b['bills'] == []
    attempts = client.get(f"/api/buildings/{b['id']}/retrieval-attempts").json()
    assert attempts[0]['status'] == 'FAILED'


def test_duplicate_meter_prevention_across_accounts(client):
    register(client, email='a@example.com')
    assert add_building(client, 'FESCO').status_code == 201
    same_user = add_building(client, 'FESCO', name='Again')
    assert same_user.status_code == 409 and same_user.json()['detail']['code'] == 'DUPLICATE_METER'
    with make_client() as b:
        register(b, email='b@example.com')
        other = add_building(b, 'FESCO')
        assert other.status_code == 409 and other.json()['detail']['code'] == 'METER_TAKEN'
        # a LESCO and FESCO connection with the same digits would be different meters; here lengths differ anyway
    # meters of a deactivated account stay reserved
    client.post('/api/auth/deactivate', json={'password': PASSWORD})
    with make_client() as c:
        register(c, email='c@example.com')
        assert add_building(c, 'FESCO').json()['detail']['code'] == 'METER_TAKEN'


@needs_samples
def test_meter_cannot_change_after_bills_exist(client):
    register(client)
    bid = add_building(client, 'FESCO').json()['id']
    r = client.patch(f'/api/buildings/{bid}', json={'customer_id': '1234567890'})
    assert r.status_code == 409 and r.json()['detail']['code'] == 'METER_LOCKED'
    ok = client.patch(f'/api/buildings/{bid}', json={'building_name': 'Renamed', 'status': 'INACTIVE'})
    assert ok.status_code == 200 and ok.json()['name'] == 'Renamed' and ok.json()['status'] == 'INACTIVE'


def test_patch_validates_customer_id_for_new_provider(client, portal):
    register(client)
    portal.error = ProviderError('down', 'PORTAL_UNAVAILABLE')
    bid = add_building(client, 'LESCO', customer_id='1234567').json()['id']
    r = client.patch(f'/api/buildings/{bid}', json={'provider': 'FESCO'})
    assert r.status_code == 422
    assert client.patch(f'/api/buildings/{bid}', json={'provider': 'FESCO', 'customer_id': '1234567890'}).status_code == 200


# ----------------------------------------------------------------- upload

@needs_samples
def test_upload_pdf_same_pipeline_and_no_duplicates(client, portal):
    register(client)
    portal.error = ProviderError('down', 'PORTAL_UNAVAILABLE')
    bid = add_building(client, 'LESCO').json()['id']
    files = {'file': ('bill.pdf', LESCO_PDF.read_bytes(), 'application/pdf')}
    r = client.post(f'/api/buildings/{bid}/upload-bill', files=files)
    assert r.status_code == 200 and len(r.json()['building']['bills']) == 13
    assert r.json()['building']['bills'][0]['retrieval_method'] == 'PDF_UPLOAD'
    again = client.post(f'/api/buildings/{bid}/upload-bill', files=files)
    assert again.status_code == 200 and len(again.json()['building']['bills']) == 13
    db = db_session()
    assert db.query(models.Bill).count() == 13
    db.close()


@needs_samples
def test_upload_rejects_wrong_files(client, portal):
    register(client)
    portal.error = ProviderError('down', 'PORTAL_UNAVAILABLE')
    bid = add_building(client, 'LESCO').json()['id']
    wrong_bill = client.post(f'/api/buildings/{bid}/upload-bill', files={'file': ('b.pdf', FESCO_PDF.read_bytes(), 'application/pdf')})
    assert wrong_bill.status_code == 422 and wrong_bill.json()['detail']['code'] == 'PROVIDER_MISMATCH'
    text = client.post(f'/api/buildings/{bid}/upload-bill', files={'file': ('b.txt', b'hello', 'text/plain')})
    assert text.status_code == 415
    corrupt = client.post(f'/api/buildings/{bid}/upload-bill', files={'file': ('b.pdf', b'%PDF-1.4 broken', 'application/pdf')})
    assert corrupt.status_code == 422 and corrupt.json()['detail']['code'] == 'INVALID_PDF'
    db = db_session()
    assert db.query(models.Bill).count() == 0
    assert db.query(models.BillRetrievalAttempt).filter_by(retrieval_method='PDF_UPLOAD', status='FAILED').count() == 2
    db.close()


def test_history_never_overwrites_existing_bill(client, portal):
    register(client)
    portal.error = ProviderError('down', 'PORTAL_UNAVAILABLE')
    bid = add_building(client, 'LESCO', customer_id='1234567').json()['id']
    db = db_session()
    building = db.get(models.Building, bid)
    sept = ExtractedBill('LESCO', '1234567', date(2026, 9, 1), 400, Decimal('20000'), Decimal('19000'))
    store_extracted_bill(db, building, sept, 'PDF_UPLOAD')
    db.commit()
    octo = ExtractedBill('LESCO', '1234567', date(2026, 10, 1), 264, Decimal('13139'), Decimal('12462'),
                         history=[{'billing_month': date(2026, 9, 1), 'units_consumed': 1, 'payable_amount': Decimal('1')},
                                  {'billing_month': date(2026, 8, 1), 'units_consumed': 510, 'payable_amount': Decimal('27313')}])
    result = store_extracted_bill(db, building, octo, 'PDF_UPLOAD')
    db.commit()
    assert result['history_added'] == 1
    sep_row = db.query(models.Bill).filter_by(building_id=bid, billing_month=date(2026, 9, 1)).one()
    assert (sep_row.record_type, sep_row.units_consumed, sep_row.payable_amount) == ('BILL', 400, Decimal('20000'))
    db.close()


# ----------------------------------------------------------------- download (Module 4)

@needs_samples
def test_download_latest_bill(client, portal):
    register(client)
    b = add_building(client, 'FESCO').json()
    latest = client.get(f"/api/buildings/{b['id']}").json()['bills'][0]
    r = client.post(f"/api/bills/{latest['id']}/download-session")
    assert r.status_code == 200
    assert r.headers['content-type'] == 'application/pdf'
    assert r.content == FESCO_PDF.read_bytes() and r.content.startswith(b'%PDF-')
    disposition = r.headers['content-disposition']
    assert f'EnergiQ_FESCO_2026-10_ending-{FESCO_ID[-4:]}.pdf' in disposition and FESCO_ID not in disposition
    assert r.headers['cache-control'].startswith('no-store')


@needs_samples
def test_download_history_record_is_unavailable(client):
    register(client)
    b = add_building(client, 'FESCO').json()
    history = client.get(f"/api/buildings/{b['id']}").json()['bills'][3]
    r = client.post(f"/api/bills/{history['id']}/download-session")
    assert r.status_code == 409 and r.json()['detail']['code'] == 'ORIGINAL_UNAVAILABLE'


@needs_samples
def test_download_detects_newer_bill_on_portal_and_portal_errors(client, portal):
    register(client)
    bid = add_building(client, 'FESCO').json()['id']
    db = db_session()
    db.query(models.Bill).filter_by(building_id=bid).filter(models.Bill.billing_month >= date(2026, 9, 1)).delete()
    db.add(models.Bill(building_id=bid, billing_month=date(2026, 9, 1), record_type='BILL', units_consumed=240,
                       payable_amount=Decimal('11875'), retrieval_method='PDF_UPLOAD'))
    db.commit()
    db.close()
    latest = client.get(f'/api/buildings/{bid}').json()['bills'][0]
    assert latest['month'] == 'Sep 2026' and latest['downloadable']
    r = client.post(f"/api/bills/{latest['id']}/download-session")
    assert r.status_code == 409 and r.json()['detail']['code'] == 'NEWER_BILL_AVAILABLE'
    portal.error = ProviderError('The FESCO bill portal could not be reached.', 'PORTAL_UNAVAILABLE', retryable=True)
    r = client.post(f"/api/bills/{latest['id']}/download-session")
    assert r.status_code == 503 and 'could not be reached' in r.json()['detail']['message']
    portal.error = None
    portal.pdfs[FESCO_ID] = b'%PDF-1.4 not a bill'
    r = client.post(f"/api/bills/{latest['id']}/download-session")
    assert r.status_code == 502


def test_download_missing_bill(client):
    register(client)
    assert client.post('/api/bills/999999/download-session').status_code == 404


# ----------------------------------------------------------------- cross-account isolation

@needs_samples
def test_cross_account_isolation(client):
    register(client, email='alice@example.com')
    building = add_building(client, 'FESCO').json()
    bid = building['id']
    bill_id = client.get(f'/api/buildings/{bid}').json()['bills'][0]['id']
    with make_client() as bob:
        register(bob, email='bob@example.com')
        assert bob.get(f'/api/buildings/{bid}').status_code == 404
        assert bob.get(f'/api/buildings/{bid}/bills').status_code == 404
        assert bob.get(f'/api/buildings/{bid}/retrieval-attempts').status_code == 404
        assert bob.get(f'/api/bills/{bill_id}').status_code == 404
        assert bob.post(f'/api/bills/{bill_id}/download-session').status_code == 404
        assert bob.patch(f'/api/buildings/{bid}', json={'building_name': 'Mine'}).status_code == 404
        assert bob.delete(f'/api/buildings/{bid}').status_code == 404
        assert bob.post(f'/api/buildings/{bid}/retrieval-session').status_code == 404
        assert bob.post(f'/api/buildings/{bid}/upload-bill', files={'file': ('b.pdf', FESCO_PDF.read_bytes(), 'application/pdf')}).status_code == 404
        assert bob.get('/api/auth/me').json()['buildings'] == []
        assert bob.get('/api/dashboard/overview').json()['buildings'] == []
        assert bob.get('/api/notifications').json() == []
    assert client.get(f'/api/buildings/{bid}').json()['name'] == 'Home'


# ----------------------------------------------------------------- dashboard

@needs_samples
def test_dashboard_overview_uses_stored_records(client):
    register(client)
    add_building(client, 'FESCO')
    add_building(client, 'LESCO', name='Shop')
    data = client.get('/api/dashboard/overview').json()
    assert data['totals'] == {'buildings': 2, 'latest_amount_all_buildings': 8961.0 + 13139.0, 'bill_records': 26}
    fesco = next(b for b in data['buildings'] if b['provider'] == 'FESCO')
    amounts = [8961, 8756, 4792, 2300, 2834, 2638, 5603, 6684, 3622, 12942, 11536, 11418, 11875]
    units = [194, 212, 134, 82, 96, 84, 116, 141, 173, 266, 249, 242, 240]
    # the 12-month window is Nov 2025 - Oct 2026 (Oct 2025 is more than 365 days earlier)
    window_amounts, window_units = amounts[:1] + amounts[2:], units[:1] + units[2:]
    assert fesco['months_in_window'] == 12
    assert fesco['total_amount_12m'] == sum(window_amounts)
    assert fesco['average_cost_per_unit'] == round(sum(window_amounts) / sum(window_units), 2)
    assert fesco['change_vs_previous_pct'] == round((8961 - 11875) / 11875 * 100, 2)
    assert fesco['customer_id_masked'].endswith(FESCO_ID[-4:]) and FESCO_ID not in str(data)


def test_history_rows_tolerate_status_codes_and_missing_payment():
    from app.services.bills import _history
    text = ('BILL HISTORY LESCO\nMONTH STATUS UNITS BILL (RS.) PAYMENT (RS.) MONTH STATUS UNITS BILL (RS.) PAYMENT (RS.)\n'
            'OCT25 EX 239 9874 9874 APR26 EX 237 11427 11427\n'
            'NOV25 199 7,378 7,378 MAY26 225 10696\n'          # unpaid month: empty payment column
            'Dec 25 N/PD 61 1641 0 JUN26 E-X 470 24287 24287\n'  # space before year, unusual status codes
            'JAN26 133 4942 4942 JUL26 EX 506 26784 26784\n'
            'FEB26 EX 119 4984 4984 AUG26 510 27313 27313\n'
            'MAR26 EX 192 8428 8428 SEP26 476 26559\n'
            'Deferred Amount Outstanding Install.')
    rows = _history(text, date(2026, 10, 1))
    assert [r['billing_month'].month for r in rows] == [10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8, 9]
    by_month = {r['billing_month']: r for r in rows}
    assert by_month[date(2026, 5, 1)] == {'billing_month': date(2026, 5, 1), 'units_consumed': 225, 'payable_amount': Decimal('10696')}
    assert by_month[date(2025, 11, 1)]['payable_amount'] == Decimal('7378')
    assert by_month[date(2025, 12, 1)]['units_consumed'] == 61
    assert by_month[date(2026, 9, 1)]['units_consumed'] == 476


@pytest.mark.parametrize('units_text', [
    'PRESENT READING\nUNITS\n109\nL.P',       # number on the next line (most bills)
    'PRESENT READING UNITS 109 DATE\n',      # number on the same line (seen on some LESCO bills)
])
def test_units_found_on_next_or_same_line(monkeypatch, units_text):
    from app.services import bills
    text = ('LAHORE ELECTRIC SUPPLY COMPANY\n'
            'https://efan.gov.pk/ NOV 26 - 1234567 - 14112742083801U - 000002353 - 11 DEC 26 - 000002447 - 14\n'
            'CONSUMER ID 1234567\n' + units_text + '\n'
            'BILL HISTORY LESCO\nMONTH STATUS UNITS BILL (RS.) PAYMENT (RS.) MONTH STATUS UNITS BILL (RS.) PAYMENT (RS.)\n'
            'NOV25 36 1073 1073 MAY26 29 865 865\n')
    monkeypatch.setattr(bills, 'pdf_text', lambda _: text)
    bill = bills.extract_bill(b'%PDF-', 'LESCO', '1234567')
    assert (bill.billing_month, bill.units_consumed, bill.payable_amount) == (date(2026, 11, 1), 109, Decimal('2353'))
