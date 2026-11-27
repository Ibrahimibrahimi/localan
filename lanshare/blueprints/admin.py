import secrets

from flask import Blueprint, jsonify, request
from sqlalchemy import func
from werkzeug.security import generate_password_hash

from ..extensions import db
from ..models import Activity, File, Setting, User
from ..permissions import log_activity
from ..security import admin_required, current_user, login_required
from ..services.realtime import broadcast_change
from ..services.storage import purge_user_data
from ..utils import json_body

bp = Blueprint("admin", __name__)


@bp.get("/api/admin/overview")
@login_required
@admin_required
def overview():
    users = User.query.order_by(User.id).all()
    files, total_bytes = db.session.query(
        func.count(File.id), func.coalesce(func.sum(File.size), 0)).one()
    activity = Activity.query.order_by(Activity.id.desc()).limit(100).all()
    invite = db.session.get(Setting, "invite_code")
    return jsonify(
        users=[{"id": row.id, "username": row.username, "is_admin": bool(row.is_admin),
                "status": row.status, "quota_bytes": row.quota_bytes,
                "created": row.created} for row in users],
        usage={"files": int(files), "bytes": int(total_bytes)},
        activity=[{"id": row.id, "username": row.user.username if row.user else "system",
                   "action": row.action, "detail": row.detail, "created": row.created}
                  for row in activity],
        invite_code=invite.value if invite else "",
    )


@bp.patch("/api/admin/users/<int:uid>")
@login_required
@admin_required
def update_user(uid):
    target = db.session.get(User, uid)
    if not target:
        return jsonify(error="Not found."), 404
    data = json_body(request)
    if "status" in data and data["status"] in ("active", "pending", "disabled"):
        target.status = data["status"]
    if "quota_bytes" in data:
        try:
            target.quota_bytes = max(0, int(data["quota_bytes"]))
        except (TypeError, ValueError):
            return jsonify(error="Invalid quota."), 400
    if "is_admin" in data:
        make_admin = bool(data["is_admin"])
        if make_admin and not target.is_admin:
            other = User.query.filter(User.is_admin.is_(True), User.id != target.id).first()
            if other:
                return jsonify(error="Only one admin is allowed."), 400
        if not make_admin and target.id == current_user().id:
            return jsonify(error="You cannot remove your own admin access."), 400
        target.is_admin = make_admin
    log_activity("update_user", current_user(), detail=target.username)
    db.session.commit()
    broadcast_change()
    return jsonify(ok=True)


@bp.delete("/api/admin/users/<int:uid>")
@login_required
@admin_required
def delete_user(uid):
    target = db.session.get(User, uid)
    if not target:
        return jsonify(error="Not found."), 404
    if target.is_admin:
        return jsonify(error="Cannot remove an admin."), 400
    username = target.username
    purge_user_data(target)
    log_activity("remove_user", current_user(), detail=username)
    db.session.commit()
    broadcast_change()
    return jsonify(ok=True)


@bp.post("/api/admin/users/<int:uid>/reset")
@login_required
@admin_required
def reset_password(uid):
    target = db.session.get(User, uid)
    if not target:
        return jsonify(error="Not found."), 404
    password = secrets.token_urlsafe(10)
    target.pw = generate_password_hash(password)
    log_activity("reset_password", current_user(), detail=target.username)
    db.session.commit()
    return jsonify(password=password)


@bp.post("/api/admin/settings")
@login_required
@admin_required
def update_settings():
    value = str(json_body(request).get("invite_code", "")).strip()
    row = db.session.get(Setting, "invite_code")
    if row is None:
        row = Setting(key="invite_code", value=value)
        db.session.add(row)
    else:
        row.value = value
    db.session.commit()
    return jsonify(ok=True)
