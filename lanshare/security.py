import secrets
from functools import wraps

from flask import jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash

from .extensions import db
from .models import LoginAttempt, User
from .utils import json_body, now, stamp


def current_user():
    uid = session.get("uid")
    return db.session.get(User, uid) if uid else None


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def csrf_protect():
    if request.method in ("GET", "HEAD", "OPTIONS") or request.endpoint == "static":
        return None
    supplied = (request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
                or json_body(request).get("csrf_token"))
    if not supplied or not secrets.compare_digest(str(supplied), session.get("csrf", "")):
        return jsonify(error="Invalid CSRF token."), 403
    return None


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            if request.path.startswith("/api/"):
                return jsonify(error="Please sign in again."), 401
            return redirect(url_for("auth.login"))
        if not user.is_active:
            if request.path.startswith("/api/"):
                return jsonify(error="Account pending approval."), 403
            return redirect(url_for("auth.pending"))
        return view(*args, **kwargs)
    return wrapper


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user or not user.is_admin:
            return jsonify(error="Admin access required."), 403
        return view(*args, **kwargs)
    return wrapper


def verify_password(user, password):
    return bool(user and check_password_hash(user.pw, password))


def is_locked(username):
    attempt = db.session.get(LoginAttempt, username)
    return bool(attempt and attempt.locked_until and attempt.locked_until > now())


def record_failure(username):
    attempt = db.session.get(LoginAttempt, username)
    if attempt is None:
        attempt = LoginAttempt(username=username, failures=0)
        db.session.add(attempt)
    attempt.failures = (attempt.failures or 0) + 1
    attempt.locked_until = stamp(900) if attempt.failures >= 5 else None
    db.session.commit()


def clear_failures(username):
    attempt = db.session.get(LoginAttempt, username)
    if attempt:
        db.session.delete(attempt)
        db.session.commit()
