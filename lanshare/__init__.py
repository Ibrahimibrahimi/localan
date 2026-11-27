import os
import secrets

from flask import Flask, jsonify
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from .config import resolve_config
from .extensions import db, socketio
from .models import Setting
from .security import csrf_protect, csrf_token
from .utils import lan_ip

LEGACY_COLUMNS = {
    "users": {
        "status": "TEXT DEFAULT 'active'",
        "quota_bytes": "INTEGER DEFAULT 0",
        "avatar_color": "TEXT",
        "avatar": "TEXT",
    },
    "files": {
        "folder_id": "INTEGER",
        "expires_at": "TEXT",
        "downloads": "INTEGER DEFAULT 0",
        "visibility": "TEXT DEFAULT 'public'",
    },
    "posts": {
        "pinned": "INTEGER DEFAULT 0",
        "expires_at": "TEXT",
        "visibility": "TEXT DEFAULT 'public'",
    },
}

INDEX_STATEMENTS = [
    "CREATE INDEX IF NOT EXISTS ix_users_username ON users(username)",
    "CREATE INDEX IF NOT EXISTS ix_files_owner_id ON files(owner_id)",
    "CREATE INDEX IF NOT EXISTS ix_files_folder_id ON files(folder_id)",
    "CREATE INDEX IF NOT EXISTS ix_posts_owner_id ON posts(owner_id)",
    "CREATE INDEX IF NOT EXISTS ix_comments_item_type ON comments(item_type)",
    "CREATE INDEX IF NOT EXISTS ix_comments_item_id ON comments(item_id)",
    "CREATE INDEX IF NOT EXISTS ix_activity_created ON activity(created)",
    "CREATE INDEX IF NOT EXISTS ix_item_recipients_user_id ON item_recipients(user_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_one_admin ON users(is_admin) WHERE is_admin = 1",
]


def _load_secret(app):
    if app.config.get("SECRET_KEY"):
        return
    path = app.config["KEY_FILE"]
    if not os.path.exists(path):
        with open(path, "w") as handle:
            handle.write(secrets.token_hex(32))
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    with open(path) as handle:
        app.config["SECRET_KEY"] = handle.read().strip()


def _ensure_schema():
    inspector = inspect(db.engine)
    for table, columns in LEGACY_COLUMNS.items():
        existing = {column["name"] for column in inspector.get_columns(table)}
        for name, ddl in columns.items():
            if name not in existing:
                db.session.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
    for statement in (
        "UPDATE users SET status='active' WHERE status IS NULL",
        "UPDATE users SET quota_bytes=0 WHERE quota_bytes IS NULL",
        "UPDATE users SET is_admin=0 WHERE is_admin IS NULL",
        "UPDATE files SET downloads=0 WHERE downloads IS NULL",
        "UPDATE files SET visibility='public' WHERE visibility IS NULL",
        "UPDATE posts SET pinned=0 WHERE pinned IS NULL",
        "UPDATE posts SET visibility='public' WHERE visibility IS NULL",
    ):
        db.session.execute(text(statement))
    db.session.commit()
    for statement in INDEX_STATEMENTS:
        try:
            with db.engine.begin() as connection:
                connection.execute(text(statement))
        except SQLAlchemyError:
            pass


def _seed_invite_code():
    invite = os.environ.get("LANSHARE_INVITE_CODE")
    if invite and db.session.get(Setting, "invite_code") is None:
        db.session.add(Setting(key="invite_code", value=invite))
        db.session.commit()


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(resolve_config(test_config))
    _load_secret(app)

    db.init_app(app)
    socketio.init_app(app, async_mode="threading")

    from .blueprints import admin, api, auth, pages, shares, sockets

    app.register_blueprint(auth.bp)
    app.register_blueprint(pages.bp)
    app.register_blueprint(api.bp)
    app.register_blueprint(admin.bp)
    app.register_blueprint(shares.bp)
    sockets.register_handlers()

    app.before_request(csrf_protect)

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response

    @app.context_processor
    def inject_globals():
        lan_url = app.config["LAN_URL"] or f"http://{lan_ip()}:{app.config['PORT']}"
        return {"csrf_token": csrf_token(), "lan_url": lan_url}

    @app.errorhandler(413)
    def too_large(_):
        return jsonify(error="File too large."), 413

    @app.get("/healthz")
    def health():
        return jsonify(status="ok")

    @app.cli.command("init-db")
    def init_db_command():
        db.create_all()
        _ensure_schema()
        print("Database initialized.")

    with app.app_context():
        db.create_all()
        _ensure_schema()
        _seed_invite_code()

    return app
