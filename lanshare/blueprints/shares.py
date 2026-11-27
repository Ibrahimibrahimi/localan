from flask import Blueprint, current_app, render_template, request, send_from_directory, session
from werkzeug.security import check_password_hash

from ..extensions import db
from ..models import File, Post, Share, User
from ..utils import now

bp = Blueprint("shares", __name__)


def _share(token):
    row = db.session.get(Share, token)
    if not row or (row.expires_at and row.expires_at <= now()):
        return None
    return row


@bp.route("/s/<token>", methods=["GET", "POST"])
def guest_share(token):
    share = _share(token)
    if share is None:
        return render_template("guest.html", error="This link has expired."), 404
    key = f"share:{token}"
    if request.method == "POST":
        supplied = request.form.get("password", "")
        if share.password_hash and check_password_hash(share.password_hash, supplied):
            session[key] = True
        else:
            return render_template("guest.html", error="Wrong password.",
                                   share=share, token=token)
    if share.password_hash and not session.get(key):
        return render_template("guest.html", share=share, token=token)
    item = db.session.get(File if share.item_type == "file" else Post, share.item_id)
    if item is None:
        return render_template("guest.html", error="Item no longer exists."), 404
    owner = db.session.get(User, share.created_by)
    return render_template("guest.html", share=share, item=item, token=token,
                           owner=owner.username if owner else "someone")


@bp.get("/s/<token>/download")
def guest_download(token):
    share = _share(token)
    if share is None:
        return "Not found", 404
    if share.password_hash and not session.get(f"share:{token}"):
        return "Not allowed", 403
    if share.item_type != "file":
        return "Not found", 404
    row = db.session.get(File, share.item_id)
    if row is None:
        return "Not found", 404
    share.downloads = (share.downloads or 0) + 1
    row.downloads = (row.downloads or 0) + 1
    db.session.commit()
    return send_from_directory(current_app.config["UPLOADS"], row.stored,
                               as_attachment=True, download_name=row.name)
