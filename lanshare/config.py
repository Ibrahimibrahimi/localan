import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def default_config():
    uploads = BASE_DIR / "uploads"
    return {
        "BASE": str(BASE_DIR),
        "UPLOADS": os.environ.get("UPLOADS", str(uploads)),
        "THUMBS": os.environ.get("THUMBS", str(uploads / ".thumbs")),
        "TEMP": os.environ.get("TEMP", str(uploads / ".parts")),
        "DB": os.environ.get("DB", str(BASE_DIR / "lanshare.db")),
        "KEY_FILE": os.environ.get("KEY_FILE", str(BASE_DIR / ".secret_key")),
        "SECRET_KEY": os.environ.get("SECRET_KEY"),
        "MAX_CONTENT_LENGTH": int(os.environ.get("MAX_UPLOAD_MB", "4096")) * 1024 * 1024,
        "DEFAULT_QUOTA_MB": int(os.environ.get("DEFAULT_QUOTA_MB", "0")),
        "CHUNK_SIZE": int(os.environ.get("CHUNK_SIZE", str(5 * 1024 * 1024))),
        "PORT": int(os.environ.get("PORT", "5000")),
        "LAN_URL": os.environ.get("LAN_URL", ""),
        "ZEROCONF": os.environ.get("MDNS", "1") != "0",
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": os.environ.get("SESSION_COOKIE_SECURE", os.environ.get("HTTPS", "0")) == "1",
        "PERMANENT_SESSION_LIFETIME": 14 * 24 * 3600,
        "SQLALCHEMY_TRACK_MODIFICATIONS": False,
        "SQLALCHEMY_ENGINE_OPTIONS": {"connect_args": {"timeout": 30}},
        "MAX_ZIP_BYTES": int(os.environ.get("MAX_ZIP_BYTES", str(500 * 1024 * 1024))),
    }


def resolve_config(test_config=None):
    config = default_config()
    if test_config:
        config.update(test_config)
    config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{config['DB']}"
    for key in ("UPLOADS", "THUMBS", "TEMP"):
        Path(config[key]).mkdir(parents=True, exist_ok=True)
    return config
