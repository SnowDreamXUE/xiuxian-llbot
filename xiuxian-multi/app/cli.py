"""Database administration commands for xiuxian-multi."""

import argparse
import getpass
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from sqlalchemy import func, select

from .auth.service import AuthService
from .db.engine import (assert_product_database, check_database,
                        create_db_engine, create_server_engine,
                        database_process_lock, ensure_database_exists,
                        make_session_factory,
                        migrate_database)
from .models.orm import (AppUser, BotAccount, BotAccountSettingValue,
                         CaptchaProvider, SystemSetting, SystemSettingValue)
from .secrets import SecretBox
from .services.config_service import ConfigService
from .settings import load_settings


def _database():
    settings = load_settings()
    engine = create_db_engine(settings)
    return settings, engine, make_session_factory(engine)


def command_migrate(_args):
    settings = load_settings()
    server_engine = create_server_engine(settings)
    engine = None
    try:
        with database_process_lock(server_engine, settings.db_name):
            ensure_database_exists(server_engine, settings.db_name)
            engine = create_db_engine(settings)
            migrate_database(engine)
            check_database(engine)
    finally:
        if engine is not None:
            engine.dispose()
        server_engine.dispose()
    print("xiuxian-multi database and schema ready")


def command_check_db(_args):
    settings, engine, sessions = _database()
    try:
        result = check_database(engine, SecretBox(settings))
        with sessions() as db:
            accounts = db.scalar(select(func.count()).select_from(BotAccount))
            providers = list(db.scalars(select(CaptchaProvider)))
            box = SecretBox(settings)
            for provider in providers:
                box.decrypt(provider.api_key_enc)
            account_secrets = list(db.scalars(select(
                BotAccountSettingValue).where(
                    BotAccountSettingValue.is_secret.is_(True))))
            for stored in account_secrets:
                if stored.field_value:
                    box.decrypt(stored.field_value.encode("latin1"))
            system_secrets = list(db.scalars(select(
                SystemSettingValue).where(SystemSettingValue.is_secret.is_(True))))
            for stored in system_secrets:
                if stored.field_value:
                    box.decrypt(stored.field_value.encode("latin1"))
        print(f"schema tables={result['tables']}; bot_accounts={accounts}; "
              f"encrypted values={len(providers) + len(account_secrets) + len(system_secrets)} decryptable")
    finally:
        engine.dispose()


def command_bootstrap(_args):
    settings, engine, sessions = _database()
    try:
        with database_process_lock(engine, settings.db_name):
            check_database(engine)
            username = settings.bootstrap_admin_username or input("管理员用户名：").strip()
            password = settings.bootstrap_admin_password or getpass.getpass("管理员临时密码：")
            auth = AuthService(ConfigService(SecretBox(settings)))
            with sessions.begin() as db:
                if db.scalar(select(AppUser.id).where(AppUser.role == "admin").limit(1)):
                    raise ValueError("管理员已存在，拒绝重复 bootstrap")
                auth.create_admin(db, username, password, bootstrap=True)
                if db.get(SystemSetting, 1) is None:
                    db.add(SystemSetting(id=1, version=1))
            print("管理员已创建，首次登录必须修改密码")
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(prog="xiuxian-multi")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="Create the database if needed and install or update the current schema")
    commands.add_parser("check-db", help="Check product marker, schema, and encrypted secrets")
    commands.add_parser("bootstrap", help="Create the first administrator")
    args = parser.parse_args()
    try:
        {"migrate": command_migrate,
         "check-db": command_check_db,
         "bootstrap": command_bootstrap}[args.command](args)
    except (ValueError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
