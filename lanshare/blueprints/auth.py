import re
import secrets

from flask import Blueprint, current_app, redirect, render_template, request, session, url_for
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from ..extensions import db
from ..models import Setting, User
from ..permissions import log_activity
from ..security import clear_failures, current_user, is_locked, record_failure, verify_password
from ..utils import now

bp = Blueprint("auth", __name__)


@bp.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        name = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        if is_locked(name):
            error = "Too many attempts. Try again in a few minutes."
        else:
            user = User.query.filter_by(username=name).first()
            if user and verify_password(user, password):
                clear_failures(name)
                if not user.is_active:
                    error = "Waiting for admin approval."
                else:
                    session.clear()
                    session["uid"] = user.id
                    log_activity("login", user)
                    db.session.commit()
                    return redirect(url_for("pages.index"))
            else:
                record_failure(name)
                error = "Wrong username or password."
    return render_template("auth.html", mode="login", error=error)


def _create_user(name, password, is_admin, status):
    return User(
        username=name,
        pw=generate_password_hash(password),
        is_admin=is_admin,
        status=status,
        quota_bytes=int(current_app.config["DEFAULT_QUOTA_MB"]) * 1024 * 1024,
        avatar_color=f"#{secrets.randbelow(0xFFFFFF):06x}",
        created=now(),
    )


@bp.route("/register", methods=["GET", "POST"])
def register():
    error = done = None
    if request.method == "POST":
        name = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        invite = db.session.get(Setting, "invite_code")
        if invite and invite.value and not secrets.compare_digest(
                request.form.get("invite_code", ""), invite.value):
            error = "Invalid invite code."
        elif not re.fullmatch(r"[a-z0-9_]{3,20}", name):
            error = "Username must be 3–20 letters, numbers or underscores."
        elif len(password) < 8:
            error = "Password needs at least 8 characters."
        else:
            first = db.session.query(User).count() == 0
            user = _create_user(name, password, first, "active" if first else "pending")
            db.session.add(user)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                if first:
                    user = _create_user(name, password, False, "pending")
                    db.session.add(user)
                    try:
                        db.session.commit()
                    except IntegrityError:
                        db.session.rollback()
                        error = "That username is taken."
                    else:
                        log_activity("register_pending", detail=name)
                        db.session.commit()
                        done = "Account created. Wait for admin approval."
                else:
                    error = "That username is taken."
            else:
                if first:
                    session.clear()
                    session["uid"] = user.id
                    return redirect(url_for("pages.index"))
                log_activity("register_pending", detail=name)
                db.session.commit()
                done = "Account created. Wait for admin approval."
    return render_template("auth.html", mode="register", error=error, done=done)


@bp.route("/logout", methods=["POST"])
def logout():
    user = current_user()
    if user:
        log_activity("logout", user)
        db.session.commit()
    session.clear()
    return redirect(url_for("auth.login"))


@bp.route("/pending")
def pending():
    return render_template("pending.html")
