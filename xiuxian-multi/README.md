# xiuxian-multi

Independent multi-account QQ bot console. This project owns its Python package, frontend, database schema, encryption key, listening port, cookies, and logs. It does not import or connect to `xiuxian-web`.

## Local setup

1. Create a dedicated empty MySQL 5.7 database and a user scoped to it.
2. Copy `.env.example` to `.env`. Set the database connection and a unique `APP_SECRET_KEY` with at least 32 characters.
3. Install Python dependencies with `python -m pip install -r requirements.txt`.
4. Run `python -m app.cli migrate`, then `python -m app.cli check-db`.
5. Run `python -m app.cli bootstrap` to create the initial administrator.
6. Build the frontend from `frontend` using `npm ci` and `npm run build`.
7. Start the single-process web server with `python run.py`.

The application listens on port 8810 by default. Account log files are reserved under `logs/xiuxian-multi/bots/{account_id}.log`, and system logs under `logs/xiuxian-multi/system/system.log`.

`migrate` only installs into an empty database. Existing unmarked databases and databases carrying another product marker are rejected. This initial version does not upgrade or import the `xiuxian-web` database.
