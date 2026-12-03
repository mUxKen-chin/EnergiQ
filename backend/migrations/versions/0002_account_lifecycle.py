"""Add revocable sessions, soft-deactivation and feedback/recovery records."""
from alembic import op
import sqlalchemy as sa

revision = '0002_account_lifecycle'
down_revision = '0001_initial'
branch_labels = None
depends_on = None


def upgrade():
    # Widen status so DEACTIVATED fits, without changing existing ACTIVE/INACTIVE values.
    op.alter_column('users', 'status', existing_type=sa.String(length=10), type_=sa.String(length=20), existing_nullable=False)
    op.add_column('users', sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))

    # A user row must never cascade-delete buildings and their bill history.
    op.drop_constraint('buildings_user_id_fkey', 'buildings', type_='foreignkey')
    op.create_foreign_key('fk_buildings_user_id_users', 'buildings', 'users', ['user_id'], ['id'], ondelete='RESTRICT')

    op.create_table(
        'auth_sessions',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('refresh_token_hash', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_auth_sessions_user_id', 'auth_sessions', ['user_id'])
    op.create_index('ix_auth_sessions_expires_at', 'auth_sessions', ['expires_at'])
    op.create_index('ix_auth_sessions_revoked_at', 'auth_sessions', ['revoked_at'])

    op.create_table(
        'account_deactivation_feedback',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('reason', sa.String(length=120), nullable=True),
        sa.Column('rating', sa.Integer(), nullable=True),
        sa.Column('additional_feedback', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_account_deactivation_feedback_user_id', 'account_deactivation_feedback', ['user_id'])

    op.create_table(
        'account_recovery_otps',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('otp_hash', sa.String(length=64), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_account_recovery_otps_user_id', 'account_recovery_otps', ['user_id'])
    op.create_index('ix_account_recovery_otps_expires_at', 'account_recovery_otps', ['expires_at'])


def downgrade():
    op.drop_table('account_recovery_otps')
    op.drop_table('account_deactivation_feedback')
    op.drop_table('auth_sessions')
    op.drop_constraint('fk_buildings_user_id_users', 'buildings', type_='foreignkey')
    op.create_foreign_key('buildings_user_id_fkey', 'buildings', 'users', ['user_id'], ['id'], ondelete='CASCADE')
    op.drop_column('users', 'deleted_at')
    op.alter_column('users', 'status', existing_type=sa.String(length=20), type_=sa.String(length=10), existing_nullable=False)
