CREATE TABLE IF NOT EXISTS schema_migrations (
  version INT NOT NULL PRIMARY KEY,
  applied_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE app_metadata (
  product_name VARCHAR(64) NOT NULL PRIMARY KEY,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT INTO app_metadata (product_name) VALUES ('xiuxian-multi');

CREATE TABLE app_users (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(64) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  role ENUM('admin','owner') NOT NULL,
  admin_singleton INT GENERATED ALWAYS AS (CASE WHEN role = 'admin' THEN 1 ELSE NULL END) STORED,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  must_change_password TINYINT(1) NOT NULL DEFAULT 1,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  UNIQUE KEY uq_app_users_single_admin (admin_singleton)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE web_sessions (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  token_hash CHAR(64) NOT NULL UNIQUE,
  user_id BIGINT NOT NULL,
  csrf_token VARCHAR(64) NOT NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  last_seen_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  idle_expires_at DATETIME(3) NOT NULL,
  absolute_expires_at DATETIME(3) NOT NULL,
  revoked_at DATETIME(3) NULL,
  KEY ix_web_sessions_user (user_id),
  CONSTRAINT fk_web_sessions_user FOREIGN KEY (user_id) REFERENCES app_users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE bot_accounts (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL,
  owner_user_id BIGINT NOT NULL UNIQUE,
  login_qq VARCHAR(16) NOT NULL,
  deleted_at DATETIME(3) NULL,
  active_login_qq VARCHAR(16) GENERATED ALWAYS AS (IF(deleted_at IS NULL, login_qq, NULL)) STORED,
  enabled TINYINT(1) NOT NULL DEFAULT 1,
  auto_start TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  UNIQUE KEY uq_bot_accounts_active_qq (active_login_qq),
  CONSTRAINT fk_bot_accounts_owner FOREIGN KEY (owner_user_id) REFERENCES app_users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE bot_account_settings (
  account_id BIGINT NOT NULL PRIMARY KEY,
  version INT NOT NULL DEFAULT 1,
  updated_by BIGINT NULL,
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  CONSTRAINT fk_account_settings_account FOREIGN KEY (account_id) REFERENCES bot_accounts(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE bot_account_setting_values (
  account_id BIGINT NOT NULL,
  field_name VARCHAR(64) NOT NULL,
  field_value TEXT NULL,
  is_secret TINYINT(1) NOT NULL DEFAULT 0,
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3),
  PRIMARY KEY (account_id, field_name),
  CONSTRAINT fk_account_setting_values_account FOREIGN KEY (account_id) REFERENCES bot_accounts(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE account_list_items (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  account_id BIGINT NOT NULL,
  list_name ENUM('dual_partners','gift_whitelist','custom_commands') NOT NULL,
  sort_order INT NOT NULL,
  payload TEXT NOT NULL,
  UNIQUE KEY uq_account_list_order (account_id, list_name, sort_order),
  CONSTRAINT fk_account_lists_account FOREIGN KEY (account_id) REFERENCES bot_accounts(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE account_captcha_settings (
  account_id BIGINT NOT NULL PRIMARY KEY,
  enabled TINYINT(1) NOT NULL DEFAULT 0,
  provider_mode ENUM('default','custom') NOT NULL DEFAULT 'custom',
  timeout_seconds INT NOT NULL DEFAULT 60,
  confidence_threshold DECIMAL(3,2) NOT NULL DEFAULT 0.80,
  click_action VARCHAR(64) NOT NULL DEFAULT 'click_inline_keyboard_button',
  CONSTRAINT fk_captcha_settings_account FOREIGN KEY (account_id) REFERENCES bot_accounts(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE captcha_ai_providers (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  account_id BIGINT NULL,
  scope ENUM('system','account') NOT NULL,
  scope_account_id BIGINT GENERATED ALWAYS AS (IF(scope = 'system', 0, account_id)) STORED,
  sort_order INT NOT NULL,
  name VARCHAR(64) NOT NULL,
  api_key_enc VARBINARY(1024) NOT NULL,
  base_url VARCHAR(512) NOT NULL,
  model VARCHAR(128) NOT NULL,
  enabled TINYINT(1) NOT NULL DEFAULT 1,
  UNIQUE KEY uq_captcha_provider_order (scope_account_id, sort_order),
  CONSTRAINT fk_captcha_provider_account FOREIGN KEY (account_id) REFERENCES bot_accounts(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE system_settings (
  id BIGINT NOT NULL PRIMARY KEY,
  version INT NOT NULL DEFAULT 1,
  updated_by BIGINT NULL,
  updated_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) ON UPDATE CURRENT_TIMESTAMP(3)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT INTO system_settings (id) VALUES (1);
CREATE TABLE system_setting_values (
  setting_id BIGINT NOT NULL,
  field_name VARCHAR(64) NOT NULL,
  field_value TEXT NULL,
  is_secret TINYINT(1) NOT NULL DEFAULT 0,
  PRIMARY KEY (setting_id, field_name),
  CONSTRAINT fk_system_setting_values_setting FOREIGN KEY (setting_id) REFERENCES system_settings(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE audit_logs (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  actor_user_id BIGINT NULL,
  account_id BIGINT NULL,
  event VARCHAR(64) NOT NULL,
  detail TEXT NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  KEY ix_audit_logs_created (created_at),
  CONSTRAINT fk_audit_logs_actor FOREIGN KEY (actor_user_id) REFERENCES app_users(id),
  CONSTRAINT fk_audit_logs_account FOREIGN KEY (account_id) REFERENCES bot_accounts(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE runtime_events (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  account_id BIGINT NOT NULL,
  kind VARCHAR(32) NOT NULL,
  summary VARCHAR(255) NOT NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  KEY ix_runtime_account_created (account_id, created_at),
  CONSTRAINT fk_runtime_events_account FOREIGN KEY (account_id) REFERENCES bot_accounts(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE bot_logs (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  account_id BIGINT NOT NULL,
  qq VARCHAR(16) NULL,
  level VARCHAR(16) NOT NULL,
  message TEXT NOT NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  KEY ix_bot_logs_account_created (account_id, created_at),
  KEY ix_bot_logs_qq_created (qq, created_at),
  CONSTRAINT fk_bot_logs_account FOREIGN KEY (account_id) REFERENCES bot_accounts(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE system_logs (
  id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  level VARCHAR(16) NOT NULL,
  message TEXT NOT NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  KEY ix_system_logs_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- immutable-identity-triggers
CREATE TRIGGER app_users_role_immutable
BEFORE UPDATE ON app_users
FOR EACH ROW
BEGIN
  IF NOT (NEW.role <=> OLD.role) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'user role is immutable';
  END IF;
END
-- migration-statement
CREATE TRIGGER bot_accounts_login_qq_immutable
BEFORE UPDATE ON bot_accounts
FOR EACH ROW
BEGIN
  IF NOT (NEW.login_qq <=> OLD.login_qq) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'login QQ is immutable';
  END IF;
END
