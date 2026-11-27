import io
import json

import qrcode
from flask import (
    Blueprint,
    current_app,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    url_for,
)

from ..extensions import db
from ..models import File
from ..permissions import can_view, log_activity
from ..security import csrf_token, current_user, login_required
from ..services.storage import mime_of, thumbnail_for
from ..utils import lan_ip

bp = Blueprint("pages", __name__)

INLINE_TYPES = {
    "image/png", "image/jpeg", "image/gif", "image/webp", "application/pdf",
    "text/plain", "audio/mpeg", "audio/mp4", "audio/wav", "audio/ogg",
    "video/mp4", "video/webm", "video/quicktime",
}


def lan_url():
    return current_app.config["LAN_URL"] or f"http://{lan_ip()}:{current_app.config['PORT']}"


@bp.get("/")
@login_required
def index():
    me = current_user()
    payload = {
        "me": {"id": me.id, "username": me.username, "admin": bool(me.is_admin),
               "avatar_color": me.avatar_color, "avatar": me.avatar,
               "quota_bytes": me.quota_bytes},
        "lan_url": lan_url(),
        "csrf": csrf_token(),
        "chunk_size": current_app.config["CHUNK_SIZE"],
    }
    return render_template("dashboard.html", me=me, config_json=json.dumps(payload))


@bp.get("/admin")
@login_required
def admin_page():
    if not current_user().is_admin:
        return redirect(url_for("pages.index"))
    return render_template("admin.html", me=current_user(), csrf=csrf_token())


@bp.get("/profile")
@login_required
def profile_page():
    return render_template("profile.html", me=current_user(), csrf=csrf_token())


@bp.get("/qr.png")
def qr_png():
    target = request.args.get("url")
    allowed = {request.host_url.rstrip("/"), lan_url().rstrip("/")}
    if not target or target.rstrip("/") not in allowed:
        target = lan_url()
    image = qrcode.make(target)
    out = io.BytesIO()
    image.save(out, format="PNG")
    out.seek(0)
    return send_file(out, mimetype="image/png")


@bp.get("/files/<int:fid>")
@login_required
def download(fid):
    row = db.session.get(File, fid)
    if not can_view(current_user(), "file", row):
        return "Not found", 404
    row.downloads = (row.downloads or 0) + 1
    log_activity("download", current_user(), "file", row.id, row.name)
    db.session.commit()
    return send_from_directory(current_app.config["UPLOADS"], row.stored,
                               as_attachment=True, download_name=row.name)


@bp.get("/preview/<int:fid>")
@login_required
def preview(fid):
    row = db.session.get(File, fid)
    if not can_view(current_user(), "file", row):
        return "Not found", 404
    mime = mime_of(row.name)
    if mime not in INLINE_TYPES:
        return redirect(url_for("pages.download", fid=fid))
    return send_from_directory(current_app.config["UPLOADS"], row.stored,
                               as_attachment=False, mimetype=mime, download_name=row.name)


@bp.get("/thumb/<int:fid>.jpg")
@login_required
def thumbnail(fid):
    row = db.session.get(File, fid)
    if not can_view(current_user(), "file", row):
        return "Not found", 404
    path = thumbnail_for(row)
    if not path:
        return "Not found", 404
    return send_from_directory(current_app.config["THUMBS"], row.stored + ".jpg",
                               mimetype="image/jpeg")
