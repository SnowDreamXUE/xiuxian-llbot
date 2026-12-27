"""SQLAlchemy mappings for the new, account-scoped schema."""

from datetime import datetime

from sqlalchemy import (BigInteger, Boolean, CHAR, CheckConstraint, Computed,
                        DateTime, ForeignKey, Integer, String, Text,
                        UniqueConstraint, VARBINARY, func)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


IDENTIFIER = BigInteger().with_variant(Integer, "sqlite")


class AppUser(Base):
    __tablename__ = "app_users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'owner')"),
        UniqueConstraint("admin_singleton", name="uq_app_users_single_admin"),
    )

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(8))
    admin_singleton: Mapped[int | None] = mapped_column(Integer,
        Computed("CASE WHEN role = 'admin' THEN 1 ELSE NULL END", persisted=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(3), server_default=func.now(3))


class BotAccount(Base):
    __tablename__ = "bot_accounts"
    __table_args__ = (UniqueConstraint("active_login_qq"),)

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100))
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("app_users.id"), unique=True)
    login_qq: Mapped[str] = mapped_column(String(16))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    auto_start: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(3), nullable=True)
    active_login_qq: Mapped[str | None] = mapped_column(String(16),
        Computed("CASE WHEN deleted_at IS NULL THEN login_qq ELSE NULL END",
                 persisted=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(3), server_default=func.now(3))


class BotAccountSetting(Base):
    __tablename__ = "bot_account_settings"

    account_id: Mapped[int] = mapped_column(ForeignKey("bot_accounts.id"), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(3), server_default=func.now(3))


class BotAccountSettingValue(Base):
    __tablename__ = "bot_account_setting_values"

    account_id: Mapped[int] = mapped_column(ForeignKey("bot_accounts.id"), primary_key=True)
    field_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    field_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_secret: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(3), server_default=func.now(3))


class AccountListItem(Base):
    __tablename__ = "account_list_items"

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("bot_accounts.id"), index=True)
    list_name: Mapped[str] = mapped_column(String(32))
    sort_order: Mapped[int] = mapped_column(Integer)
    payload: Mapped[str] = mapped_column(Text)


class AccountCaptchaSetting(Base):
    __tablename__ = "account_captcha_settings"

    account_id: Mapped[int] = mapped_column(ForeignKey("bot_accounts.id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    provider_mode: Mapped[str] = mapped_column(String(8), default="custom")
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=60)
    confidence_threshold: Mapped[float] = mapped_column(default=0.80)
    click_action: Mapped[str] = mapped_column(String(64), default="click_inline_keyboard_button")


class CaptchaProvider(Base):
    __tablename__ = "captcha_ai_providers"

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True, autoincrement=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("bot_accounts.id"), nullable=True, index=True)
    scope: Mapped[str] = mapped_column(String(8))
    scope_account_id: Mapped[int] = mapped_column(BigInteger,
        Computed("CASE WHEN scope = 'system' THEN 0 ELSE account_id END",
                 persisted=True))
    sort_order: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(64))
    api_key_enc: Mapped[bytes] = mapped_column(VARBINARY(1024))
    base_url: Mapped[str] = mapped_column(String(512))
    model: Mapped[str] = mapped_column(String(128))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class SystemSetting(Base):
    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class SystemSettingValue(Base):
    __tablename__ = "system_setting_values"

    setting_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    field_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    field_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_secret: Mapped[bool] = mapped_column(Boolean, default=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"), nullable=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("bot_accounts.id"), nullable=True)
    event: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(3), server_default=func.now(3))


class RuntimeEvent(Base):
    __tablename__ = "runtime_events"

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("bot_accounts.id"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    summary: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(3), server_default=func.now(3))


class BotLog(Base):
    __tablename__ = "bot_logs"

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("bot_accounts.id"), index=True)
    qq: Mapped[str | None] = mapped_column(String(16), nullable=True)
    level: Mapped[str] = mapped_column(String(16))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(3), server_default=func.now(3))


class SystemLog(Base):
    __tablename__ = "system_logs"

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True, autoincrement=True)
    level: Mapped[str] = mapped_column(String(16))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(3), server_default=func.now(3))


class WebSession(Base):
    __tablename__ = "web_sessions"

    id: Mapped[int] = mapped_column(IDENTIFIER, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(CHAR(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_users.id"), index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(3), server_default=func.now(3))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(3), server_default=func.now(3))
    idle_expires_at: Mapped[datetime] = mapped_column(DateTime(3))
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime(3))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(3), nullable=True)
