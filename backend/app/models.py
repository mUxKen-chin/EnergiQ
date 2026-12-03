from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def now_utc():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = 'users'
    __table_args__ = (Index('ix_users_email', 'email'),)  # created by migration 0001
    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(10), default='USER')
    status: Mapped[str] = mapped_column(String(20), default='ACTIVE', index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)
    buildings: Mapped[list['Building']] = relationship(back_populates='owner')


class Building(Base):
    __tablename__ = 'buildings'
    # A physical electricity connection (provider + Customer ID) may belong to one account only.
    __table_args__ = (UniqueConstraint('provider', 'customer_id', name='uq_buildings_provider_customer'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), index=True)
    building_name: Mapped[str] = mapped_column(String(120))
    customer_id: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(20))
    city: Mapped[str] = mapped_column(String(80), default='')
    status: Mapped[str] = mapped_column(String(20), default='ACTIVE')
    retrieval_status: Mapped[str] = mapped_column(String(20), default='IDLE')
    retrieval_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retrieval_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)
    owner: Mapped[User] = relationship(back_populates='buildings')
    bills: Mapped[list['Bill']] = relationship(
        back_populates='building', cascade='all, delete-orphan', order_by='Bill.billing_month.desc()'
    )


class Bill(Base):
    __tablename__ = 'bills'
    __table_args__ = (
        UniqueConstraint('building_id', 'billing_month', name='uq_building_billing_month'),
        Index('ix_bills_building_month', 'building_id', 'billing_month'),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey('buildings.id', ondelete='CASCADE'), index=True)
    billing_month: Mapped[date] = mapped_column(Date)  # always the first day of the billing month
    record_type: Mapped[str] = mapped_column(String(10), default='BILL')
    units_consumed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_bill_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    payable_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    amount_after_due: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    retrieval_method: Mapped[str] = mapped_column(String(20))
    retrieval_status: Mapped[str] = mapped_column(String(20), default='SUCCESS')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)
    building: Mapped[Building] = relationship(back_populates='bills')


class AdminActivityLog(Base):
    __tablename__ = 'admin_activity_logs'
    id: Mapped[int] = mapped_column(primary_key=True)
    administrator_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), index=True)
    action_type: Mapped[str] = mapped_column(String(50))
    target_entity: Mapped[str] = mapped_column(String(50))
    target_entity_id: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class BillRetrievalAttempt(Base):
    __tablename__ = 'bill_retrieval_attempts'
    id: Mapped[int] = mapped_column(primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey('buildings.id', ondelete='CASCADE'), index=True)
    retrieval_method: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), index=True)
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class AuthSession(Base):
    __tablename__ = 'auth_sessions'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    refresh_token_hash: Mapped[str] = mapped_column(String(64))
    # The previous refresh token stays valid for a few seconds after rotation so that two
    # tabs refreshing at the same moment do not sign the user out. Reuse after that window
    # is treated as token theft and revokes the session.
    previous_refresh_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)


class AccountDeactivationFeedback(Base):
    __tablename__ = 'account_deactivation_feedback'
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), index=True)
    reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    additional_feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class EmailOTP(Base):
    """One-time codes for password reset and account restoration (stored hashed)."""

    __tablename__ = 'email_otps'
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    purpose: Mapped[str] = mapped_column(String(30), index=True)
    otp_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    action_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
