"""Database connection helpers and fail-closed product/schema checks."""

from contextlib import contextmanager
import hashlib
from pathlib import Path
import re

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker

from ..settings import Settings


MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"


class DatabaseProcessLockError(RuntimeError):
    pass


class DatabaseProcessLock:
    """MySQL advisory lock held on one connection for the process lifetime."""

    def __init__(self, connection, name: str):
        self.connection = connection
        self.name = name
        self.connection_id = connection.execute(
            text("SELECT CONNECTION_ID()")).scalar_one()
        self._released = False

    def assert_held(self) -> None:
        try:
            owner = self.connection.execute(text(
                "SELECT IS_USED_LOCK(:name)"), {"name": self.name}).scalar_one_or_none()
        except Exception as error:
            raise DatabaseProcessLockError(
                "数据库进程锁连接已失效") from error
        if owner != self.connection_id:
            raise DatabaseProcessLockError(
                "xiuxian-multi 数据库进程锁已丢失")

    def release(self) -> None:
        if self._released:
            return
        try:
            self.connection.execute(text(
                "SELECT RELEASE_LOCK(:name)"), {"name": self.name})
        finally:
            self.connection.close()
            self._released = True


@contextmanager
def database_process_lock(engine, database_name: str, timeout: int = 0):
    lock = acquire_database_process_lock(engine, database_name, timeout)
    try:
        yield lock
    finally:
        lock.release()


def acquire_database_process_lock(engine, database_name: str,
                                  timeout: int = 0) -> DatabaseProcessLock:
    database_digest = hashlib.sha256(database_name.encode("utf-8")).hexdigest()[:48]
    lock_name = f"xiuxian_multi:{database_digest}"
    connection = engine.connect()
    try:
        acquired = connection.execute(text(
            "SELECT GET_LOCK(:name, :timeout)"),
            {"name": lock_name, "timeout": timeout}).scalar_one_or_none()
        if acquired != 1:
            raise DatabaseProcessLockError(
                "另一个 xiuxian-multi Web 或数据库维护进程正在运行")
        return DatabaseProcessLock(connection, lock_name)
    except BaseException:
        connection.close()
        raise


def create_db_engine(settings: Settings):
    url = URL.create("mysql+pymysql", username=settings.db_user,
        password=settings.db_password, host=settings.db_host,
        port=settings.db_port, database=settings.db_name,
        query={"charset": "utf8mb4"})
    # Web and bootstrap keep one connection checked out for the process lock.
    return create_engine(url, pool_pre_ping=True, pool_recycle=1800,
        pool_size=max(2, settings.db_pool_size), max_overflow=0,
        connect_args={"connect_timeout": settings.db_connect_timeout,
                      "autocommit": False})


def create_server_engine(settings: Settings):
    url = URL.create("mysql+pymysql", username=settings.db_user,
        password=settings.db_password, host=settings.db_host,
        port=settings.db_port, query={"charset": "utf8mb4"})
    # migrate holds the advisory lock while checking or creating the database.
    return create_engine(url, pool_pre_ping=True, pool_recycle=1800,
        pool_size=2, max_overflow=0,
        connect_args={"connect_timeout": settings.db_connect_timeout,
                      "autocommit": False})


def ensure_database_exists(engine, database_name: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_$-]{1,64}", database_name):
        raise ValueError(
            "DB_NAME 只能包含英文字母、数字、下划线、美元符号和连字符")
    with engine.begin() as connection:
        exists = connection.execute(text(
            "SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA "
            "WHERE SCHEMA_NAME = :database_name"),
            {"database_name": database_name}).scalar_one_or_none()
        if exists:
            return
        connection.execute(text(
            f"CREATE DATABASE `{database_name}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"))


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)


def assert_product_database(engine, allow_empty: bool = False) -> None:
    tables = set(inspect(engine).get_table_names())
    if not tables:
        if allow_empty:
            return
        raise RuntimeError("数据库为空，请先运行本项目的 migrate")
    if "app_metadata" not in tables:
        raise RuntimeError("数据库没有 xiuxian-multi 产品标记，拒绝访问")
    with engine.connect() as connection:
        names = set(connection.execute(text(
            "SELECT product_name FROM app_metadata")).scalars())
    if names != {"xiuxian-multi"}:
        raise RuntimeError("数据库产品标记不匹配，拒绝访问")
    if "schema_migrations" not in tables:
        raise RuntimeError("schema_migrations 表缺失，请检查数据库恢复状态")


def applied_versions(engine) -> set[int]:
    assert_product_database(engine)
    with engine.connect() as connection:
        return {int(version) for version in connection.execute(
            text("SELECT version FROM schema_migrations")).scalars()}


def pending_migrations(engine) -> list[Path]:
    versions = applied_versions(engine)
    migrations = sorted(MIGRATIONS_DIR.glob("*.sql"))
    known_versions = {int(path.stem.split("_", 1)[0]) for path in migrations}
    unknown_versions = versions - known_versions
    if unknown_versions:
        rendered = ", ".join(str(version) for version in sorted(unknown_versions))
        raise RuntimeError(f"数据库包含当前版本不认识的 schema migration: {rendered}")
    return [path for path in migrations
            if int(path.stem.split("_", 1)[0]) not in versions]


def migrate_database(engine) -> None:
    tables = set(inspect(engine).get_table_names())
    if not tables:
        _apply_migration(engine, MIGRATIONS_DIR / "001_init.sql")
        return
    assert_product_database(engine)
    for migration in pending_migrations(engine):
        _apply_migration(engine, migration)
    _ensure_identity_triggers(engine)


def _apply_migration(engine, migration: Path) -> None:
    sql = migration.read_text(encoding="utf-8")
    statements = _migration_statements(sql)
    version = int(migration.stem.split("_", 1)[0])
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
        connection.execute(text(
            "INSERT INTO schema_migrations (version) VALUES (:version)"),
            {"version": version})


def _migration_statements(sql: str) -> list[str]:
    marker = "-- immutable-identity-triggers"
    base_sql, trigger_sql = (sql.split(marker, 1) if marker in sql
                             else (sql, ""))
    base_statements = [part.strip() for part in base_sql.split(";")
                       if part.strip()]
    trigger_statements = [part.strip() for part in
                          trigger_sql.split("-- migration-statement")
                          if part.strip()]
    return base_statements + trigger_statements


def _ensure_identity_triggers(engine) -> None:
    sql = (MIGRATIONS_DIR / "001_init.sql").read_text(encoding="utf-8")
    marker = "-- immutable-identity-triggers"
    if marker not in sql:
        raise RuntimeError("001_init.sql 缺少身份保护触发器定义")
    trigger_sql = sql.split(marker, 1)[1]
    create_statements = [part.strip() for part in
                         trigger_sql.split("-- migration-statement")
                         if part.strip()]
    definitions = {}
    for statement in create_statements:
        parts = statement.split(None, 3)
        if len(parts) != 4 or parts[0].upper() != "CREATE" \
                or parts[1].upper() != "TRIGGER":
            raise RuntimeError("001_init.sql 包含无效的身份保护触发器")
        definitions[parts[2]] = statement

    expected_names = ("app_users_role_immutable",
                      "bot_accounts_login_qq_immutable")
    if set(definitions) != set(expected_names):
        raise RuntimeError("001_init.sql 的身份保护触发器定义不完整")
    with engine.begin() as connection:
        existing = {
            row[0]: row[1]
            for row in connection.execute(text(
                "SELECT TRIGGER_NAME, ACTION_STATEMENT "
                "FROM INFORMATION_SCHEMA.TRIGGERS "
                "WHERE TRIGGER_SCHEMA = DATABASE() "
                "AND TRIGGER_NAME IN (:role_trigger, :qq_trigger)"),
                {"role_trigger": expected_names[0],
                 "qq_trigger": expected_names[1]})
        }
        for name in expected_names:
            statement = definitions[name]
            body = statement.split("FOR EACH ROW", 1)[1].strip()
            current_body = existing.get(name)
            if current_body and " ".join(current_body.lower().split()) == \
                    " ".join(body.lower().split()):
                continue
            if current_body:
                connection.execute(text(f"DROP TRIGGER `{name}`"))
            connection.execute(text(statement))


def check_database(engine, secret_box=None) -> dict:
    assert_product_database(engine)
    pending = pending_migrations(engine)
    if pending:
        raise RuntimeError("数据库缺少 migration: " + ", ".join(p.name for p in pending))
    tables = set(inspect(engine).get_table_names())
    required = {"app_users", "bot_accounts", "bot_account_settings",
                "bot_account_setting_values", "account_list_items",
                "account_captcha_settings", "captcha_ai_providers",
                "system_settings", "system_setting_values", "audit_logs",
                "runtime_events", "bot_logs", "system_logs"}
    missing = required - tables
    if missing:
        raise RuntimeError("数据库缺少数据表: " + ", ".join(sorted(missing)))
    return {"tables": len(tables), "accounts": None,
            "secret_check": "not_requested" if secret_box is None else "ready"}
