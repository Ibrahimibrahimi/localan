import os
from contextlib import nullcontext

from ..extensions import db
from ..models import File, Post, Share, UploadSession, file_tags
from ..permissions import delete_item_relations
from ..utils import now
from .storage import remove_file_assets


def purge_expired(app=None):
    context = app.app_context() if app is not None else nullcontext()
    removed = 0
    with context:
        cutoff = now()
        for row in File.query.filter(File.expires_at.isnot(None),
                                     File.expires_at <= cutoff).all():
            remove_file_assets(row)
            delete_item_relations("file", row.id)
            db.session.execute(file_tags.delete().where(file_tags.c.file_id == row.id))
            db.session.delete(row)
            removed += 1
        for row in Post.query.filter(Post.expires_at.isnot(None),
                                     Post.expires_at <= cutoff).all():
            delete_item_relations("post", row.id)
            db.session.delete(row)
            removed += 1
        Share.query.filter(Share.expires_at.isnot(None),
                           Share.expires_at <= cutoff).delete()
        stale = UploadSession.query.filter(
            UploadSession.created < _day_ago(), UploadSession.status == "open").all()
        for row in stale:
            part = os.path.join(app.config["TEMP"] if app else _temp_dir(), row.id)
            if os.path.exists(part):
                os.remove(part)
            db.session.delete(row)
        db.session.commit()
    return removed


def _day_ago():
    from datetime import datetime, timedelta
    return (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")


def _temp_dir():
    from flask import current_app
    return current_app.config["TEMP"]
