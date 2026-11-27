from sqlalchemy import func, or_

from .extensions import db
from .models import Activity, Comment, File, Post, Reaction, Recipient, UserSeen
from .utils import now


def visible_files(user):
    if user.is_admin:
        return File.query
    return File.query.filter(or_(
        File.visibility == "public",
        File.owner_id == user.id,
        File.id.in_(db.select(Recipient.item_id).where(
            Recipient.item_type == "file", Recipient.user_id == user.id)),
    ))


def visible_posts(user):
    if user.is_admin:
        return Post.query
    return Post.query.filter(or_(
        Post.visibility == "public",
        Post.owner_id == user.id,
        Post.id.in_(db.select(Recipient.item_id).where(
            Recipient.item_type == "post", Recipient.user_id == user.id)),
    ))


def recipient_ids(kind, item_id):
    rows = Recipient.query.filter_by(item_type=kind, item_id=item_id).all()
    return [row.user_id for row in rows]


def set_recipients(kind, item_id, user_ids):
    Recipient.query.filter_by(item_type=kind, item_id=item_id).delete()
    seen = set()
    for uid in user_ids or []:
        try:
            uid = int(uid)
        except (TypeError, ValueError):
            continue
        if uid not in seen:
            seen.add(uid)
            db.session.add(Recipient(item_type=kind, item_id=item_id, user_id=uid))


def can_view(user, kind, row):
    if not row:
        return False
    if user.is_admin or row.owner_id == user.id or row.visibility == "public":
        return True
    return Recipient.query.filter_by(item_type=kind, item_id=row.id,
                                     user_id=user.id).first() is not None


def can_edit(user, row):
    return bool(row and (user.is_admin or row.owner_id == user.id))


def log_activity(action, user=None, item_type=None, item_id=None, detail=None):
    db.session.add(Activity(
        user_id=user.id if user else None,
        action=action,
        item_type=item_type,
        item_id=item_id,
        detail=(str(detail)[:500] if detail is not None else None),
        created=now(),
    ))


def used_bytes(user_id):
    total = db.session.query(func.coalesce(func.sum(File.size), 0)).filter(
        File.owner_id == user_id).scalar()
    return int(total or 0)


def quota_exceeded(user, extra):
    quota = user.quota_bytes or 0
    return bool(quota and used_bytes(user.id) + extra > quota)


def delete_item_relations(kind, item_id):
    Recipient.query.filter_by(item_type=kind, item_id=item_id).delete()
    Comment.query.filter_by(item_type=kind, item_id=item_id).delete()
    Reaction.query.filter_by(item_type=kind, item_id=item_id).delete()
    UserSeen.query.filter_by(item_type=kind, item_id=item_id).delete()
