from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    # Store UTC as naive timestamps for consistent MySQL DATETIME behavior.
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        UniqueConstraint("phone", name="uq_users_phone"),
        CheckConstraint("role != 'customer' OR password_hash IS NULL", name="ck_users_customer_no_password"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), index=True)
    phone: Mapped[Optional[str]] = mapped_column(String(15))
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    password_hash: Mapped[Optional[str]] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="customer", index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    subscriptions: Mapped[list["Subscription"]] = relationship(back_populates="customer", order_by="Subscription.id")
    requests: Mapped[list["VerificationRequest"]] = relationship(back_populates="customer")
    pin: Mapped[Optional["CustomerPin"]] = relationship(cascade="all, delete-orphan")


class CustomerPin(Base):
    __tablename__ = "customer_pins"

    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    pin_hash: Mapped[str] = mapped_column(String(255))
    version: Mapped[int] = mapped_column(Integer, default=1)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    claimed: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[Optional[datetime]] = mapped_column(DateTime)

    # Prevent stale writes when the PIN is replaced.
    __mapper_args__ = {"version_id_col": version, "version_id_generator": False}

    @property
    def is_permanent(self) -> bool:
        # Any remaining temporary credentials from revision 0006 require an admin reset.
        return self.expires_at is None and not self.claimed

    @property
    def status(self) -> str:
        if not self.is_permanent:
            return "Requiere nuevo PIN"
        if self.locked_until and self.locked_until > utcnow():
            return "PIN bloqueado"
        return "PIN permanente"


class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    provider: Mapped[str] = mapped_column(String(80), nullable=False, default="Netflix")
    account_label: Mapped[str] = mapped_column(String(120), nullable=False)
    account_email: Mapped[Optional[str]] = mapped_column(String(255))
    account_username: Mapped[Optional[str]] = mapped_column(String(120))
    # Preserve historical plans without requiring one for new subscriptions.
    plan_label: Mapped[Optional[str]] = mapped_column(String(120))
    start_date: Mapped[Optional[date]] = mapped_column(Date)
    months_paid: Mapped[Optional[int]] = mapped_column(Integer)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    customer: Mapped[Optional[User]] = relationship(back_populates="subscriptions")
    requests: Mapped[list["VerificationRequest"]] = relationship(back_populates="subscription")

    @property
    def status(self) -> str:
        if not self.is_active:
            return "Pausada"
        if self.start_date is not None:
            today = date.today()
            if today < self.start_date:
                return "Programada"
            if self.expires_at and today >= self.expires_at.date():
                return "Vencida"
        elif self.expires_at and utcnow() >= self.expires_at:
            # Previous records used precise UTC timestamps.
            return "Vencida"
        return "Activa"

    @property
    def is_archived(self) -> bool:
        return self.status in {"Pausada", "Vencida"}


class VerificationRequest(Base):
    __tablename__ = "verification_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    subscription_id: Mapped[int] = mapped_column(ForeignKey("subscriptions.id", ondelete="RESTRICT"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)
    summary: Mapped[str] = mapped_column(String(240), nullable=False)
    admin_note: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    customer: Mapped[User] = relationship(back_populates="requests")
    subscription: Mapped[Subscription] = relationship(back_populates="requests")


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
