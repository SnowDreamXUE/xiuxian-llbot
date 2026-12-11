# xiuxian-multi

Independent multi-account QQ bot console. This project owns its Python package, frontend, database schema, encryption key, listening port, cookies, and logs. It does not import or connect to `xiuxian-web`.

## Local setup

See [部署、备份恢复与排障](DEPLOY.md) and [首版说明](RELEASE_NOTES.md).

1. Create a dedicated MySQL 5.7 server account for the application. The account needs permission to create the configured database on first install, then manage its schema.
2. Copy `.env.example` to `.env`. Set the database connection and a unique `APP_SECRET_KEY` with at least 32 characters.
3. Install Python dependencies with `python -m pip install -r requirements.txt`.
4. Run `python -m app.cli migrate`. It creates the configured database when absent and installs the complete current schema. On an existing development database it creates or updates the identity-protection triggers from the same schema file.
5. Run `python -m app.cli bootstrap` to create the initial administrator.
6. Build the frontend from `frontend` using `npm ci` and `npm run build`.
7. Start the single-process web server with `python run.py`.

The application listens on port 8810 by default. Account log files are reserved under `logs/xiuxian-multi/bots/{account_id}.log`, and system logs under `logs/xiuxian-multi/system/system.log`.

`migrate` is the single database setup and schema-upgrade command. Existing unmarked databases and databases carrying another product marker are rejected. This initial version does not upgrade or import the `xiuxian-web` database. Run `check-db` separately when you want an explicit schema and encrypted-secret diagnostic.
