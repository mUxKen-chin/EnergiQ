"""Meter uniqueness, typed billing months, richer bill fields, OTP purposes, safer refresh rotation.

- buildings.consumer_id is renamed to customer_id (the term printed on LESCO/FESCO bills).
- (provider, customer_id) becomes unique across all accounts. The upgrade refuses to run while
  duplicate registrations exist instead of deleting anyone's data.
- bills.billing_month becomes a DATE (first day of the month) so ordering is chronological.
- bills gain record_type, due_date and amount_after_due.
- buildings gain retrieval_status/message/updated_at for background retrieval.
- account_recovery_otps becomes email_otps with a purpose column, so password-reset and
  account-restore codes can never be used interchangeably.
- auth_sessions keep the previous refresh-token hash for a short rotation grace window.
"""
from alembic import op
import sqlalchemy as sa

revision = '0003_integrity_and_recovery'
down_revision = '0002_account_lifecycle'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()

    duplicates = bind.execute(sa.text(
        'SELECT provider, consumer_id, COUNT(*) FROM buildings '
        'GROUP BY provider, consumer_id HAVING COUNT(*) > 1'
    )).fetchall()
    if duplicates:
        listed = ', '.join(f'{p}:{c} ({n} rows)' for p, c, n in duplicates)
        raise RuntimeError(
            'Cannot add the cross-account meter uniqueness constraint because duplicate '
            f'registrations exist: {listed}. Resolve them manually, then rerun the migration.'
        )

    # --- buildings ---------------------------------------------------------------
    op.alter_column('buildings', 'consumer_id', new_column_name='customer_id')
    op.drop_constraint('uq_user_consumer', 'buildings', type_='unique')
    op.create_unique_constraint('uq_buildings_provider_customer', 'buildings', ['provider', 'customer_id'])
    op.alter_column('buildings', 'status', existing_type=sa.String(10), type_=sa.String(20), existing_nullable=False)
    op.add_column('buildings', sa.Column('retrieval_status', sa.String(20), nullable=False, server_default='IDLE'))
    op.add_column('buildings', sa.Column('retrieval_message', sa.Text(), nullable=True))
    op.add_column('buildings', sa.Column('retrieval_updated_at', sa.DateTime(timezone=True), nullable=True))

    # --- bills ---------------------------------------------------------------------
    # Existing values are stored as 'Mon YYYY' (e.g. 'Oct 2026').
    op.alter_column(
        'bills', 'billing_month', existing_type=sa.String(20), type_=sa.Date(),
        postgresql_using="to_date(billing_month, 'Mon YYYY')", existing_nullable=False,
    )
    op.add_column('bills', sa.Column('record_type', sa.String(10), nullable=False, server_default='BILL'))
    op.add_column('bills', sa.Column('due_date', sa.Date(), nullable=True))
    op.add_column('bills', sa.Column('amount_after_due', sa.Numeric(12, 2), nullable=True))
    # Rows saved from a bill's history table never had a current-bill amount.
    op.execute("UPDATE bills SET record_type = 'HISTORY' WHERE current_bill_amount IS NULL")
    op.execute("UPDATE bills SET retrieval_method = 'AUTOMATIC' WHERE retrieval_method = 'API'")
    op.execute("UPDATE bill_retrieval_attempts SET retrieval_method = 'AUTOMATIC' WHERE retrieval_method = 'API'")

    # --- OTPs ----------------------------------------------------------------------
    op.rename_table('account_recovery_otps', 'email_otps')
    op.execute('ALTER INDEX ix_account_recovery_otps_user_id RENAME TO ix_email_otps_user_id')
    op.execute('ALTER INDEX ix_account_recovery_otps_expires_at RENAME TO ix_email_otps_expires_at')
    op.add_column('email_otps', sa.Column('purpose', sa.String(30), nullable=False, server_default='ACCOUNT_RESTORE'))
    op.alter_column('email_otps', 'purpose', server_default=None)
    op.create_index('ix_email_otps_purpose', 'email_otps', ['purpose'])
    op.add_column('email_otps', sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('email_otps', sa.Column('action_token_hash', sa.String(64), nullable=True))
    op.add_column('email_otps', sa.Column('action_token_expires_at', sa.DateTime(timezone=True), nullable=True))

    # --- sessions ------------------------------------------------------------------
    op.add_column('auth_sessions', sa.Column('previous_refresh_token_hash', sa.String(64), nullable=True))
    op.add_column('auth_sessions', sa.Column('rotated_at', sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column('auth_sessions', 'rotated_at')
    op.drop_column('auth_sessions', 'previous_refresh_token_hash')

    op.drop_column('email_otps', 'action_token_expires_at')
    op.drop_column('email_otps', 'action_token_hash')
    op.drop_column('email_otps', 'verified_at')
    op.drop_index('ix_email_otps_purpose', table_name='email_otps')
    op.execute("DELETE FROM email_otps WHERE purpose <> 'ACCOUNT_RESTORE'")
    op.drop_column('email_otps', 'purpose')
    op.execute('ALTER INDEX ix_email_otps_expires_at RENAME TO ix_account_recovery_otps_expires_at')
    op.execute('ALTER INDEX ix_email_otps_user_id RENAME TO ix_account_recovery_otps_user_id')
    op.rename_table('email_otps', 'account_recovery_otps')

    op.execute("UPDATE bill_retrieval_attempts SET retrieval_method = 'API' WHERE retrieval_method = 'AUTOMATIC'")
    op.execute("UPDATE bills SET retrieval_method = 'API' WHERE retrieval_method = 'AUTOMATIC'")
    op.drop_column('bills', 'amount_after_due')
    op.drop_column('bills', 'due_date')
    op.drop_column('bills', 'record_type')
    op.alter_column(
        'bills', 'billing_month', existing_type=sa.Date(), type_=sa.String(20),
        postgresql_using="to_char(billing_month, 'Mon YYYY')", existing_nullable=False,
    )

    op.drop_column('buildings', 'retrieval_updated_at')
    op.drop_column('buildings', 'retrieval_message')
    op.drop_column('buildings', 'retrieval_status')
    op.alter_column('buildings', 'status', existing_type=sa.String(20), type_=sa.String(10), existing_nullable=False)
    op.drop_constraint('uq_buildings_provider_customer', 'buildings', type_='unique')
    op.create_unique_constraint('uq_user_consumer', 'buildings', ['user_id', 'customer_id'])
    op.alter_column('buildings', 'customer_id', new_column_name='consumer_id')
