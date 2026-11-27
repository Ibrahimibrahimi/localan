import os
import secrets
import tempfile
import zipfile

from flask import current_app
from werkzeug.utils import secure_filename

from ..extensions import db
from ..models import File
from ..permissions import log_activity
from ..utils import now


def mime_of(name):
    import mimetypes
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


def save_upload(storage, user, folder_id=None, expires=None, visibility="public"):
    name = secure_filename(storage.filename) or "file"
    stored = secrets.token_hex(16)
    path = os.path.join(current_app.config["UPLOADS"], stored)
    storage.save(path)
    row = File(stored=stored, name=name, size=os.path.getsize(path), owner_id=user.id,
               created=now(), folder_id=folder_id, expires_at=expires,
               visibility=visibility)
    db.session.add(row)
    db.session.flush()
    log_activity("upload", user, "file", row.id, name)
    return row


def remove_file_assets(row):
    for folder, suffix in ((current_app.config["UPLOADS"], ""),
                           (current_app.config["THUMBS"], ".jpg")):
        path = os.path.join(folder, row.stored + suffix)
        if os.path.exists(path):
            os.remove(path)


def thumbnail_for(row):
    cached = os.path.join(current_app.config["THUMBS"], row.stored + ".jpg")
    if os.path.exists(cached):
        return cached
    if mime_of(row.name) not in {"image/png", "image/jpeg", "image/gif", "image/webp"}:
        return None
    from PIL import Image
    try:
        with Image.open(os.path.join(current_app.config["UPLOADS"], row.stored)) as image:
            image.thumbnail((320, 320))
            image.convert("RGB").save(cached, "JPEG", quality=75)
        return cached
    except Exception:  # noqa: BLE001 - Pillow can raise decoder-specific errors
        return None


def build_zip(rows):
    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as handle:
        path = handle.name
    used = set()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for row in rows:
            name = secure_filename(row.name) or "file"
            if name in used:
                name = f"{row.id}-{name}"
            used.add(name)
            archive.write(os.path.join(current_app.config["UPLOADS"], row.stored), name)
    return path


def remove_avatar(user):
    if user.avatar:
        path = os.path.join(current_app.config["UPLOADS"], user.avatar)
        if os.path.exists(path):
            os.remove(path)


def purge_user_data(user):
    from ..models import (
        Activity,
        Clipboard,
        Comment,
        LoginAttempt,
        Reaction,
        Recipient,
        Share,
        UploadSession,
        UserSeen,
    )
    from ..permissions import delete_item_relations

    for row in list(user.files):
        remove_file_assets(row)
        delete_item_relations("file", row.id)
        row.tags.clear()
    for row in list(user.posts):
        delete_item_relations("post", row.id)
    for row in UploadSession.query.filter_by(user_id=user.id).all():
        part = os.path.join(current_app.config["TEMP"], row.id)
        if os.path.exists(part):
            os.remove(part)
        db.session.delete(row)
    remove_avatar(user)
    Recipient.query.filter_by(user_id=user.id).delete()
    Reaction.query.filter_by(user_id=user.id).delete()
    Comment.query.filter_by(user_id=user.id).delete()
    UserSeen.query.filter_by(user_id=user.id).delete()
    Clipboard.query.filter_by(user_id=user.id).delete()
    Share.query.filter_by(created_by=user.id).delete()
    LoginAttempt.query.filter_by(username=user.username).delete()
    Activity.query.filter_by(user_id=user.id).update({"user_id": None})
    db.session.delete(user)
