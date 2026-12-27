"""User and bot creation rules for administrator managed onboarding."""

import json
import re

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models.orm import AppUser, BotAccount, AuditLog, SystemSetting
from ..services.config_service import ConfigService
from ..services.config_schema import ConfigError
from .passwords import hash_password


_USERNAME = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")


class AuthService:
    def __init__(self, config: ConfigService):
        self.config = config

    def create_admin(self, db: Session, username: str, password: str,
                     actor: AppUser | None = None, *,
                     bootstrap: bool = False) -> AppUser:
        if not bootstrap:
            raise PermissionError("管理员只能通过 bootstrap 创建")
        if db.scalar(select(AppUser.id).where(
                AppUser.role == "admin").limit(1)) is not None:
            raise ValueError("管理员已存在，拒绝重复创建")
        self._validate_credentials(username, password)
        user = AppUser(username=username.strip(), password_hash=hash_password(password),
                       role="admin", is_active=True, must_change_password=True)
        db.add(user)
        db.flush()
        db.add(AuditLog(actor_user_id=actor.id if actor else None, event="user.create_admin",
                        detail=json.dumps({"user_id": user.id})))
        return user

    def create_owner_with_account(self, db: Session, *, username: str,
                                  password: str, login_qq: str, bot_name: str,
                                  initial_config: dict,
                                  actor: AppUser | None = None) -> tuple[AppUser, BotAccount]:
        if actor is None or actor.role != "admin" or not actor.is_active:
            raise PermissionError("仅启用的管理员可以创建 Owner 与 Bot")
        self._validate_credentials(username, password)
        qq = str(login_qq or "").strip()
        if not qq.isdigit() or len(qq) > 16:
            raise ValueError("Owner 创建时必须填写有效挂机 QQ")
        if not bot_name.strip() or len(bot_name.strip()) > 100:
            raise ValueError("Bot 名称不能为空且不能超过 100 个字符")
        try:
            with db.begin_nested():
                owner = AppUser(username=username.strip(),
                    password_hash=hash_password(password), role="owner",
                    is_active=True, must_change_password=True)
                db.add(owner)
                db.flush()
                account = BotAccount(name=bot_name.strip(), owner_user_id=owner.id,
                                    login_qq=qq, enabled=True, auto_start=False)
                db.add(account)
                db.flush()
                self.config.initialize_account(db, account, initial_config)
                if db.get(SystemSetting, 1) is None:
                    db.add(SystemSetting(id=1, version=1))
                    db.flush()
                db.add(AuditLog(actor_user_id=actor.id, account_id=account.id,
                    event="owner.create_with_bot",
                    detail=json.dumps({"owner_user_id": owner.id,
                                       "login_qq": qq})))
            return owner, account
        except IntegrityError as error:
            raise ValueError("用户名、Owner 绑定或挂机 QQ 已存在") from error
        except ConfigError:
            raise

    @staticmethod
    def _validate_credentials(username: str, password: str) -> None:
        if not _USERNAME.fullmatch((username or "").strip()):
            raise ValueError("用户名需为 3–64 位字母、数字或 . _ -")
        if len(password or "") < 8:
            raise ValueError("临时密码至少需要 8 个字符")
