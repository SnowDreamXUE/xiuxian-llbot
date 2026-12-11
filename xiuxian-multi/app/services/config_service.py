"""Versioned account settings, lists, and encrypted provider credentials."""

import json

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.orm import Session

from ..models.orm import (
    AccountCaptchaSetting, AccountListItem, AppUser, AuditLog, BotAccount, BotAccountSetting,
    BotAccountSettingValue, CaptchaProvider, SystemSetting, SystemSettingValue,
)
from ..secrets import SecretBox
from .config_schema import (FIELD_DEFS, FIELD_NAMES, SECRET_FIELDS, ConfigError,
                            validate_field, validate_full_config, validate_ws_url)


class VersionConflict(RuntimeError):
    def __init__(self, current_version: int):
        super().__init__("配置已被其他请求修改，请刷新后重试")
        self.current_version = current_version


def account_defaults(login_qq: str) -> dict:
    values = {field["name"]: field["default"] for field in FIELD_DEFS}
    values["self_qq"] = int(login_qq)
    return values


class ConfigService:
    def __init__(self, secret_box: SecretBox):
        self.secret_box = secret_box

    def initialize_account(self, db: Session, account: BotAccount,
                           initial: dict | None = None) -> None:
        values = account_defaults(account.login_qq)
        supplied = dict(initial or {})
        if "self_qq" in supplied and str(supplied.pop("self_qq")) != account.login_qq:
            raise ConfigError("登录 QQ 必须与建档时绑定的 QQ 一致")
        validated = validate_full_config(supplied)
        values.update(validated)
        if not values.get("ws_url") or not values.get("group_id"):
            raise ConfigError("新档案必须填写 WebSocket 地址和目标群号")
        db.add(BotAccountSetting(account_id=account.id, version=1))
        db.add(AccountCaptchaSetting(account_id=account.id, enabled=False,
            provider_mode="custom", timeout_seconds=60,
            confidence_threshold=0.80,
            click_action="click_inline_keyboard_button"))
        for name, value in values.items():
            if name == "self_qq":
                continue
            self._upsert_account_value(db, account.id, name, value,
                                       name in SECRET_FIELDS)
        db.flush()

    def get_account_config(self, db: Session, account_id: int,
                           include_secrets: bool = False) -> dict:
        account = self._account(db, account_id)
        row = db.get(BotAccountSetting, account_id)
        if row is None:
            raise ValueError("账号设置尚未初始化")
        stored = {value.field_name: value for value in db.scalars(
            select(BotAccountSettingValue).where(
                BotAccountSettingValue.account_id == account_id))}
        values = account_defaults(account.login_qq)
        for field in FIELD_DEFS:
            name = field["name"]
            item = stored.get(name)
            if item is None:
                continue
            raw = item.field_value
            if item.is_secret:
                raw = self.secret_box.decrypt(raw.encode("latin1")) if raw else ""
                if not include_secrets:
                    raw = None
            elif raw is not None:
                raw = json.loads(raw) if raw.startswith(("[", "{", '"')) else raw
            if name == "access_token" and not include_secrets:
                values[name] = None
            else:
                try:
                    values[name] = validate_field(name, raw)
                except ConfigError:
                    values[name] = raw
        if not include_secrets:
            try:
                validate_ws_url(values["ws_url"])
            except ConfigError:
                values["ws_url"] = ""
        values["self_qq"] = int(account.login_qq)
        values["version"] = row.version
        values["auto_start"] = bool(account.auto_start)
        captcha = db.get(AccountCaptchaSetting, account_id)
        if captcha is None:
            raise ValueError("验证码设置尚未初始化")
        values["captcha_ai_enabled"] = bool(captcha.enabled)
        values["captcha_provider_mode"] = captcha.provider_mode
        values["captcha_ai_timeout"] = float(captcha.timeout_seconds)
        values["captcha_ai_confidence_threshold"] = float(
            captcha.confidence_threshold)
        values["captcha_click_action"] = captcha.click_action
        values["secret_status"] = {
            name: {"configured": name in stored and bool(stored[name].field_value)}
            for name in SECRET_FIELDS
        }
        return values

    def load_bot_config(self, db: Session, account_id: int) -> dict:
        """Build the decrypted, runtime-only configuration for one account."""
        account = self._account(db, account_id)
        values = self.get_account_config(db, account_id, include_secrets=True)
        validate_ws_url(values["ws_url"])
        captcha = db.get(AccountCaptchaSetting, account_id)
        if captcha is None:
            raise ValueError("验证码设置尚未初始化")
        values.pop("version", None)
        values.pop("secret_status", None)
        values["account_id"] = account.id
        values["bot_name"] = account.name
        values["account_enabled"] = bool(account.enabled)
        values["auto_start"] = bool(account.auto_start)
        values["captcha_provider_mode"] = captcha.provider_mode
        values["captcha_ai_enabled"] = bool(captcha.enabled)
        values["captcha_ai_timeout"] = float(captcha.timeout_seconds)
        values["captcha_ai_confidence_threshold"] = float(
            captcha.confidence_threshold)
        values["captcha_click_action"] = captcha.click_action

        provider_scope = ("system" if captcha.provider_mode == "default"
                          else "account")
        provider_account_id = (None if provider_scope == "system"
                               else account_id)
        providers = db.scalars(select(CaptchaProvider).where(
            CaptchaProvider.scope == provider_scope,
            CaptchaProvider.account_id == provider_account_id,
            CaptchaProvider.enabled.is_(True)).order_by(
                CaptchaProvider.sort_order))
        values["captcha_ai_providers"] = [{
            "name": provider.name,
            "api_key": self.secret_box.decrypt(provider.api_key_enc),
            "base_url": provider.base_url,
            "model": provider.model,
        } for provider in providers]
        values["_dual_partners"] = [
            (item["dao_id"], item["count"])
            for item in self.list_items(db, account_id, "dual_partners")]
        values["auto_gift_whitelist"] = [
            item["qq"]
            for item in self.list_items(db, account_id, "gift_whitelist")]
        values["_custom_commands"] = [
            {key: value for key, value in item.items() if key != "enabled"}
            for item in self.list_items(db, account_id, "custom_commands")
            if item["enabled"]]
        return values

    def save_account_config(self, db: Session, account_id: int, values: dict,
                            expected_version: int, actor_id: int) -> int:
        account = self._account(db, account_id)
        row = db.scalar(select(BotAccountSetting).where(
            BotAccountSetting.account_id == account_id).with_for_update())
        if row is None:
            raise ValueError("账号设置尚未初始化")
        if row.version != expected_version:
            raise VersionConflict(row.version)
        submitted = dict(values)
        if "self_qq" in submitted:
            raise ConfigError("登录 QQ 不可修改")
        auto_start = submitted.pop("auto_start", None)
        if submitted.keys() - FIELD_NAMES:
            raise ConfigError("包含不可修改的配置字段")
        clean = validate_full_config(submitted)
        merged = self.get_account_config(db, account_id, include_secrets=True)
        merged.update(clean)
        if merged.get("reconnect_max_seconds", 60) < merged.get("reconnect_initial_seconds", 5):
            raise ConfigError("重连最大间隔不能小于初始间隔")
        for name, value in clean.items():
            self._upsert_account_value(db, account_id, name, value,
                                       name in SECRET_FIELDS)
        if auto_start is not None:
            account.auto_start = _parse_bool(auto_start)
        row.version += 1
        row.updated_by = actor_id
        db.add(AuditLog(actor_user_id=actor_id, account_id=account_id,
            event="account.config.save",
            detail=json.dumps({"fields": sorted(clean)})))
        db.flush()
        return row.version

    def replace_list(self, db: Session, account_id: int, list_name: str,
                     items: list[dict], actor_id: int,
                     expected_version: int | None = None) -> int:
        self._account(db, account_id)
        if list_name not in {"dual_partners", "gift_whitelist", "custom_commands"}:
            raise ConfigError("未知名单类型")
        clean = [_validate_list_item(list_name, item) for item in items]
        row = db.scalar(select(BotAccountSetting).where(
            BotAccountSetting.account_id == account_id).with_for_update())
        if row is None:
            raise ValueError("账号设置尚未初始化")
        if expected_version is not None and row.version != expected_version:
            raise VersionConflict(row.version)
        db.execute(delete(AccountListItem).where(
            AccountListItem.account_id == account_id,
            AccountListItem.list_name == list_name))
        for order, item in enumerate(clean):
            db.add(AccountListItem(account_id=account_id, list_name=list_name,
                                   sort_order=order,
                                   payload=json.dumps(item, ensure_ascii=False)))
        row.version += 1
        row.updated_by = actor_id
        db.add(AuditLog(actor_user_id=actor_id, account_id=account_id,
            event="account.list.replace",
            detail=json.dumps({"list_name": list_name,
                               "count": len(clean)})))
        db.flush()
        return row.version

    def list_items(self, db: Session, account_id: int,
                   list_name: str) -> list[dict]:
        self._account(db, account_id)
        rows = db.scalars(select(AccountListItem).where(
            AccountListItem.account_id == account_id,
            AccountListItem.list_name == list_name).order_by(
                AccountListItem.sort_order))
        return [json.loads(row.payload) for row in rows]

    def replace_providers(self, db: Session, providers: list[dict],
                          actor: AppUser,
                          account_id: int | None = None,
                          expected_version: int | None = None) -> int:
        if not actor.is_active:
            raise PermissionError("用户已停用")
        if account_id is not None:
            account = self._account(db, account_id)
            if actor.role != "admin" and account.owner_user_id != actor.id:
                raise PermissionError("无权修改该账号的 Provider")
        elif actor.role != "admin":
            raise PermissionError("只有管理员可以修改系统默认 Provider")
        setting = db.get(SystemSetting, 1, with_for_update=True) if account_id is None \
            else db.get(BotAccountSetting, account_id, with_for_update=True)
        if expected_version is not None and setting.version != expected_version:
            raise VersionConflict(setting.version)
        scope = "system" if account_id is None else "account"
        old_rows = list(db.scalars(select(CaptchaProvider).where(
            CaptchaProvider.scope == scope,
            CaptchaProvider.account_id == account_id)))
        old_by_name = {row.name: row for row in old_rows}
        clean = []
        for index, item in enumerate(providers):
            name = str(item.get("name") or "").strip()[:64]
            url = str(item.get("base_url") or "").strip()
            model = str(item.get("model") or "").strip()
            key = str(item.get("api_key") or "").strip()
            if not name or not model or not url.startswith("https://"):
                raise ConfigError(f"Provider {index + 1} 缺少名称、HTTPS endpoint 或模型")
            if not key and name in old_by_name and old_by_name[name].base_url == url:
                key = self.secret_box.decrypt(old_by_name[name].api_key_enc)
            if not key:
                raise ConfigError(f"Provider {name} 必须填写 API key")
            clean.append((name, url, model, key, _parse_bool(item.get("enabled", True))))
        for row in old_rows:
            db.delete(row)
        db.flush()
        for order, (name, url, model, key, enabled) in enumerate(clean):
            db.add(CaptchaProvider(
                account_id=account_id, scope=scope, sort_order=order,
                name=name, base_url=url, model=model,
                api_key_enc=self.secret_box.encrypt(key), enabled=enabled))
        setting.version += 1
        db.add(AuditLog(actor_user_id=actor.id, account_id=account_id,
                        event="captcha_provider.replace",
                        detail=json.dumps({"scope": scope,
                                           "count": len(clean)})))
        db.flush()
        return setting.version

    def provider_status(self, db: Session, actor: AppUser,
                        account_id: int | None = None) -> list[dict]:
        if not actor.is_active:
            raise PermissionError("用户已停用")
        if account_id is None:
            if actor.role != "admin":
                raise PermissionError("只有管理员可以查看系统默认 Provider")
        else:
            account = self._account(db, account_id)
            if actor.role != "admin" and account.owner_user_id != actor.id:
                raise PermissionError("无权查看该账号的 Provider")
        scope = "system" if account_id is None else "account"
        rows = db.scalars(select(CaptchaProvider).where(
            CaptchaProvider.scope == scope,
            CaptchaProvider.account_id == account_id).order_by(
                CaptchaProvider.sort_order))
        return [{"name": row.name, "base_url": row.base_url,
                 "model": row.model, "enabled": row.enabled,
                 "api_key_configured": True, "api_key": None}
                for row in rows]

    def save_captcha_settings(self, db: Session, account_id: int,
                              form: dict, expected_version: int,
                              actor: AppUser) -> int:
        account = self._account(db, account_id)
        if not actor.is_active or (actor.role != "admin"
                                   and account.owner_user_id != actor.id):
            raise PermissionError("无权修改该账号的验证码设置")
        setting_version = db.scalar(select(BotAccountSetting).where(
            BotAccountSetting.account_id == account_id).with_for_update())
        if setting_version is None:
            raise ValueError("账号设置尚未初始化")
        if setting_version.version != expected_version:
            raise VersionConflict(setting_version.version)
        enabled = _parse_bool(form.get("enabled", False))
        provider_mode = str(form.get("provider_mode") or "").strip()
        if provider_mode not in {"default", "custom"}:
            raise ConfigError("Provider 来源必须是 default 或 custom")
        try:
            timeout = int(form.get("timeout_seconds", 60))
            threshold = float(form.get("confidence_threshold", 0.8))
        except (TypeError, ValueError) as error:
            raise ConfigError("验证码超时或置信度格式无效") from error
        if not 5 <= timeout <= 600:
            raise ConfigError("验证码超时必须在 5 到 600 秒之间")
        if not 0 < threshold <= 1:
            raise ConfigError("置信度阈值必须大于 0 且不超过 1")
        click_action = str(form.get("click_action") or "").strip()
        if not click_action or len(click_action) > 64:
            raise ConfigError("验证码按钮 action 不能为空")
        scope = "system" if provider_mode == "default" else "account"
        has_provider = self.provider_availability(db, account_id)[f"{provider_mode}_available"]
        if enabled and not has_provider:
            label = "系统默认" if scope == "system" else "本账号自有"
            raise ConfigError(f"启用验证码 AI 前请配置至少一个可用的{label} Provider")
        captcha = db.get(AccountCaptchaSetting, account_id)
        if captcha is None:
            raise ValueError("验证码设置尚未初始化")
        captcha.enabled = enabled
        captcha.provider_mode = provider_mode
        captcha.timeout_seconds = timeout
        captcha.confidence_threshold = threshold
        captcha.click_action = click_action
        setting_version.version += 1
        setting_version.updated_by = actor.id
        db.add(AuditLog(actor_user_id=actor.id, account_id=account_id,
            event="captcha_settings.save",
            detail=json.dumps({"enabled": enabled,
                               "provider_mode": provider_mode})))
        db.flush()
        return setting_version.version

    def provider_availability(self, db: Session, account_id: int) -> dict:
        scopes = set(db.scalars(select(CaptchaProvider.scope).where(
            CaptchaProvider.enabled.is_(True), or_(
                and_(CaptchaProvider.scope == "system", CaptchaProvider.account_id.is_(None)),
                and_(CaptchaProvider.scope == "account", CaptchaProvider.account_id == account_id)
            )).distinct()))
        return {"default_available": "system" in scopes,
                "custom_available": "account" in scopes}

    def _account(self, db: Session, account_id: int) -> BotAccount:
        account = db.get(BotAccount, account_id)
        if account is None or account.deleted_at is not None:
            raise ValueError("账号不存在")
        return account

    def _upsert_account_value(self, db: Session, account_id: int, name: str,
                              value, is_secret: bool) -> None:
        row = db.get(BotAccountSettingValue, (account_id, name))
        if value is None:
            serialized = None
        elif is_secret:
            serialized = (self.secret_box.encrypt(str(value)).decode("latin1")
                          if str(value) else None)
        elif isinstance(value, (dict, list)):
            serialized = json.dumps(value, ensure_ascii=False)
        else:
            serialized = str(value)
        if row is None:
            db.add(BotAccountSettingValue(account_id=account_id,
                field_name=name, field_value=serialized, is_secret=is_secret))
        else:
            row.field_value = serialized
            row.is_secret = is_secret


def _parse_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "on", "yes"}:
        return True
    if text in {"0", "false", "off", "no"}:
        return False
    raise ConfigError("布尔配置只能是 true 或 false")


def _validate_list_item(name: str, item: dict) -> dict:
    if not isinstance(item, dict):
        raise ConfigError("名单项目必须为对象")
    if name == "dual_partners":
        dao_id = str(item.get("dao_id") or "").strip()
        count = int(item.get("count", 0))
        if not dao_id or len(dao_id) > 64 or count < 1:
            raise ConfigError("双修名单需要有效道号和正次数")
        return {"dao_id": dao_id, "count": count}
    if name == "gift_whitelist":
        qq = str(item.get("qq") or "").strip()
        if not qq.isdigit() or len(qq) > 16:
            raise ConfigError("赠送名单必须是 QQ 号")
        return {"qq": qq}
    command = str(item.get("command") or "").strip()
    time = str(item.get("time") or "").strip()
    if not command or len(command) > 255 or len(time) != 5 or time[2] != ":":
        raise ConfigError("自定义指令需要有效时间和指令")
    count = int(item.get("count", 1))
    interval = int(item.get("interval", 0))
    if count < 1 or interval < 0:
        raise ConfigError("自定义指令次数或间隔无效")
    return {"time": time, "command": command, "count": count,
            "interval": interval, "enabled": _parse_bool(item.get("enabled", True))}
