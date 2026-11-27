import os
import re
import secrets

from flask import Blueprint, after_this_request, current_app, jsonify, request, send_file, url_for
from sqlalchemy import and_, or_
from werkzeug.security import generate_password_hash
from werkzeug.utils import secure_filename

from ..extensions import db, socketio
from ..models import (
    Clipboard,
    Comment,
    File,
    Folder,
    LinkMeta,
    Message,
    Post,
    Reaction,
    Share,
    Tag,
    UploadSession,
    User,
    UserSeen,
)
from ..permissions import (
    can_edit,
    can_view,
    delete_item_relations,
    log_activity,
    quota_exceeded,
    set_recipients,
    used_bytes,
    visible_files,
    visible_posts,
)
from ..security import csrf_token, current_user, login_required, verify_password
from ..services.expiry import purge_expired
from ..services.link_preview import fetch_link_meta
from ..services.markdown import render_markdown
from ..services.realtime import broadcast_change, broadcast_notify
from ..services.storage import build_zip, remove_file_assets, save_upload
from ..utils import json_body, now, stamp, upload_size

bp = Blueprint("api", __name__)


def _int_or_none(value):
    try:
        return int(value) if value not in (None, "", "null") else None
    except (TypeError, ValueError):
        return None


def _folder_for(user, value):
    folder_id = _int_or_none(value)
    if folder_id is None:
        return None
    folder = db.session.get(Folder, folder_id)
    return folder.id if folder and folder.owner_id == user.id else None


def _visibility(value):
    return value if value in ("public", "private", "selected") else "public"


def user_dict(user):
    return {"id": user.id, "username": user.username, "admin": bool(user.is_admin),
            "avatar_color": user.avatar_color, "avatar": user.avatar}


def file_dict(row, me):
    return {
        "id": row.id,
        "name": row.name,
        "size": row.size,
        "created": row.created,
        "owner": row.owner.username,
        "owner_id": row.owner_id,
        "folder_id": row.folder_id,
        "folder": row.folder.name if row.folder and row.folder.owner_id == me.id else None,
        "expires_at": row.expires_at,
        "downloads": row.downloads,
        "visibility": row.visibility,
        "tags": [tag.name for tag in row.tags],
    }


def post_dict(row):
    data = {
        "id": row.id,
        "kind": row.kind,
        "body": row.body,
        "created": row.created,
        "owner": row.owner.username,
        "owner_id": row.owner_id,
        "pinned": bool(row.pinned),
        "expires_at": row.expires_at,
        "visibility": row.visibility,
    }
    if row.kind == "markdown":
        data["html"] = render_markdown(row.body)
    return data


def comment_dict(row):
    return {"id": row.id, "item_type": row.item_type, "item_id": row.item_id,
            "user_id": row.user_id, "owner": row.owner.username if row.owner else "?",
            "body": row.body, "created": row.created}


def reaction_dict(row):
    return {"item_type": row.item_type, "item_id": row.item_id,
            "user_id": row.user_id, "emoji": row.emoji}


@bp.get("/api/csrf")
def csrf_api():
    return jsonify(token=csrf_token())


@bp.get("/api/state")
@login_required
def state():
    purge_expired()
    me = current_user()
    files = visible_files(me).order_by(File.id.desc()).limit(500).all()
    posts = visible_posts(me).order_by(Post.pinned.desc(), Post.id.desc()).limit(300).all()
    folders = Folder.query.filter_by(owner_id=me.id).order_by(Folder.name).all()
    tags = Tag.query.filter_by(owner_id=me.id).order_by(Tag.name).all()
    users = User.query.filter_by(status="active").order_by(User.id).all()
    file_ids = [row.id for row in files]
    post_ids = [row.id for row in posts]

    clauses = []
    if file_ids:
        clauses.append(and_(Reaction.item_type == "file", Reaction.item_id.in_(file_ids)))
    if post_ids:
        clauses.append(and_(Reaction.item_type == "post", Reaction.item_id.in_(post_ids)))
    reactions = Reaction.query.filter(or_(*clauses)).all() if clauses else []

    clauses = []
    if file_ids:
        clauses.append(and_(Comment.item_type == "file", Comment.item_id.in_(file_ids)))
    if post_ids:
        clauses.append(and_(Comment.item_type == "post", Comment.item_id.in_(post_ids)))
    comments = (Comment.query.filter(or_(*clauses)).order_by(Comment.id.desc()).limit(300).all()
                if clauses else [])

    messages = Message.query.order_by(Message.id.desc()).limit(100).all()
    clipboard = db.session.get(Clipboard, me.id)
    urls = [row.body for row in posts if row.kind == "link"]
    metas = LinkMeta.query.filter(LinkMeta.url.in_(urls)).all() if urls else []
    seen = UserSeen.query.filter_by(user_id=me.id).all()
    seen_set = {(row.item_type, row.item_id) for row in seen}
    files_data = [file_dict(row, me) for row in files]
    posts_data = [post_dict(row) for row in posts]
    file_tags = [{"file_id": row["id"], "name": name}
                 for row in files_data for name in row["tags"]]
    return jsonify(
        me=user_dict(me) | {"quota_bytes": me.quota_bytes},
        files=files_data,
        posts=posts_data,
        folders=[{"id": row.id, "name": row.name} for row in folders],
        tags=[{"id": row.id, "name": row.name} for row in tags],
        file_tags=file_tags,
        users=[user_dict(row) for row in users],
        reactions=[reaction_dict(row) for row in reactions],
        comments=[comment_dict(row) for row in comments],
        messages=[{"id": row.id, "user_id": row.user_id,
                   "owner": row.user.username if row.user else "?",
                   "body": row.body, "created": row.created} for row in messages],
        link_meta=[{"url": row.url, "title": row.title, "description": row.description,
                    "image": row.image} for row in metas],
        clipboard=clipboard.body if clipboard else "",
        unseen={"file": [row.id for row in files if ("file", row.id) not in seen_set],
                "post": [row.id for row in posts if ("post", row.id) not in seen_set]},
        used=used_bytes(me.id),
    )


@bp.post("/api/folders")
@login_required
def create_folder():
    name = str(json_body(request).get("name", "")).strip()[:80]
    if not name:
        return jsonify(error="Name required."), 400
    me = current_user()
    if not Folder.query.filter_by(owner_id=me.id, name=name).first():
        db.session.add(Folder(owner_id=me.id, name=name, created=now()))
        db.session.commit()
    broadcast_change()
    return jsonify(ok=True)


@bp.delete("/api/folders/<int:fid>")
@login_required
def delete_folder(fid):
    row = db.session.get(Folder, fid)
    if not row or row.owner_id != current_user().id:
        return jsonify(error="Not found."), 404
    File.query.filter_by(folder_id=fid).update({"folder_id": None})
    db.session.delete(row)
    db.session.commit()
    broadcast_change()
    return jsonify(ok=True)


@bp.post("/api/tags")
@login_required
def create_tag():
    name = str(json_body(request).get("name", "")).strip()[:40]
    if not name:
        return jsonify(error="Name required."), 400
    me = current_user()
    if not Tag.query.filter_by(owner_id=me.id, name=name).first():
        db.session.add(Tag(owner_id=me.id, name=name))
        db.session.commit()
    broadcast_change()
    return jsonify(ok=True)


@bp.delete("/api/tags/<int:tid>")
@login_required
def delete_tag(tid):
    row = db.session.get(Tag, tid)
    if not row or row.owner_id != current_user().id:
        return jsonify(error="Not found."), 404
    row.files.clear()
    db.session.delete(row)
    db.session.commit()
    broadcast_change()
    return jsonify(ok=True)


@bp.post("/api/files")
@login_required
def upload():
    me = current_user()
    incoming = list(request.files.getlist("files"))
    if quota_exceeded(me, sum(upload_size(item) for item in incoming)):
        return jsonify(error="Storage quota exceeded."), 413
    data = json_body(request) if request.is_json else request.form.to_dict()
    folder_id = _folder_for(me, data.get("folder_id"))
    expires = stamp(data.get("expires"))
    visibility = _visibility(data.get("visibility"))
    recipients = (data.get("recipients") or [] if request.is_json
                  else request.form.getlist("recipients"))
    saved = []
    for storage in incoming:
        row = save_upload(storage, me, folder_id, expires, visibility)
        if visibility == "selected":
            set_recipients("file", row.id, recipients)
        saved.append(row.id)
    db.session.commit()
    broadcast_notify(f"{me.username} shared {len(saved)} file(s)")
    broadcast_change()
    return jsonify(saved=saved)


@bp.post("/api/uploads/init")
@login_required
def upload_init():
    me = current_user()
    data = json_body(request)
    session_id = data.get("session_id")
    if session_id:
        existing = db.session.get(UploadSession, session_id)
        if existing and existing.user_id == me.id and existing.status == "open":
            return jsonify(id=existing.id, offset=existing.received,
                           chunk_size=existing.chunk_size)
    size = int(data.get("size") or 0)
    if quota_exceeded(me, size):
        return jsonify(error="Storage quota exceeded."), 413
    sid = secrets.token_urlsafe(18)
    stored = secrets.token_hex(16)
    row = UploadSession(id=sid, user_id=me.id,
                        name=secure_filename(data.get("name", "")) or "file",
                        size=size, chunk_size=current_app.config["CHUNK_SIZE"],
                        received=0, stored=stored,
                        folder_id=_folder_for(me, data.get("folder_id")),
                        expires_at=stamp(data.get("expires")), created=now(),
                        status="open")
    db.session.add(row)
    db.session.commit()
    open(os.path.join(current_app.config["TEMP"], sid), "wb").close()
    return jsonify(id=sid, offset=0, chunk_size=row.chunk_size)


@bp.put("/api/uploads/<sid>")
@login_required
def upload_chunk(sid):
    row = db.session.get(UploadSession, sid)
    if not row or row.user_id != current_user().id or row.status != "open":
        return jsonify(error="Upload not found."), 404
    chunk = request.get_data(cache=False)
    if row.received + len(chunk) > row.size:
        return jsonify(error="Chunk exceeds declared size."), 400
    path = os.path.join(current_app.config["TEMP"], sid)
    with open(path, "r+b") as handle:
        handle.seek(row.received)
        handle.write(chunk)
    row.received += len(chunk)
    db.session.commit()
    return jsonify(received=row.received, total=row.size)


@bp.post("/api/uploads/<sid>/complete")
@login_required
def upload_complete(sid):
    me = current_user()
    row = db.session.get(UploadSession, sid)
    if not row or row.user_id != me.id or row.status != "open":
        return jsonify(error="Upload not found."), 404
    temp_path = os.path.join(current_app.config["TEMP"], sid)
    if not os.path.exists(temp_path) or os.path.getsize(temp_path) != row.size:
        return jsonify(error="Upload incomplete.", offset=row.received), 409
    os.replace(temp_path, os.path.join(current_app.config["UPLOADS"], row.stored))
    file_row = File(stored=row.stored, name=row.name, size=row.size, owner_id=me.id,
                    created=now(), folder_id=row.folder_id, expires_at=row.expires_at,
                    visibility="public")
    db.session.add(file_row)
    row.status = "done"
    db.session.flush()
    log_activity("upload", me, "file", file_row.id, row.name)
    db.session.commit()
    broadcast_notify(f"{me.username} shared {row.name}")
    broadcast_change()
    return jsonify(saved=file_row.id)


@bp.patch("/api/files/<int:fid>")
@login_required
def patch_file(fid):
    me = current_user()
    row = db.session.get(File, fid)
    if not can_view(me, "file", row):
        return jsonify(error="Not found."), 404
    if not can_edit(me, row):
        return jsonify(error="Not allowed."), 403
    data = json_body(request)
    if "name" in data:
        row.name = secure_filename(str(data["name"])) or row.name
    if "folder_id" in data:
        row.folder_id = _folder_for(me, data["folder_id"])
    if "visibility" in data:
        row.visibility = _visibility(data["visibility"])
    if "recipients" in data:
        set_recipients("file", row.id, data["recipients"])
    log_activity("update_file", me, "file", row.id)
    db.session.commit()
    broadcast_change()
    return jsonify(ok=True)


@bp.delete("/api/files/<int:fid>")
@login_required
def delete_file(fid):
    me = current_user()
    row = db.session.get(File, fid)
    if not can_view(me, "file", row):
        return jsonify(error="Not found."), 404
    if not can_edit(me, row):
        return jsonify(error="You can only delete your own files."), 403
    remove_file_assets(row)
    delete_item_relations("file", row.id)
    row.tags.clear()
    db.session.delete(row)
    log_activity("delete_file", me, "file", fid, row.name)
    db.session.commit()
    broadcast_change()
    return jsonify(ok=True)


@bp.post("/api/files/<int:fid>/tags")
@login_required
def set_file_tags(fid):
    me = current_user()
    row = db.session.get(File, fid)
    if not can_edit(me, row):
        return jsonify(error="Not allowed."), 403
    names = [str(name).strip()[:40] for name in json_body(request).get("tags", [])
             if str(name).strip()]
    tags = []
    for name in names:
        tag = Tag.query.filter_by(owner_id=me.id, name=name).first()
        if tag is None:
            tag = Tag(owner_id=me.id, name=name)
            db.session.add(tag)
            db.session.flush()
        tags.append(tag)
    row.tags = tags
    db.session.commit()
    broadcast_change()
    return jsonify(ok=True)


@bp.get("/api/files/zip")
@login_required
def zip_download():
    me = current_user()
    ids = [int(value) for value in request.args.get("ids", "").split(",") if value.isdigit()][:100]
    if not ids:
        return jsonify(error="No files selected."), 400
    rows = [row for row in (db.session.get(File, fid) for fid in ids)
            if can_view(me, "file", row)]
    if not rows:
        return jsonify(error="No accessible files."), 404
    if sum(row.size for row in rows) > current_app.config["MAX_ZIP_BYTES"]:
        return jsonify(error="Archive too large (500 MB limit)."), 413
    path = build_zip(rows)
    @after_this_request
    def cleanup(response):
        os.remove(path)
        return response
    log_activity("download_zip", me, detail=",".join(map(str, ids)))
    db.session.commit()
    return send_file(path, mimetype="application/zip", as_attachment=True,
                     download_name="lanshare-files.zip")


@bp.post("/api/posts")
@login_required
def add_post():
    me = current_user()
    data = json_body(request)
    body = str(data.get("body", "")).strip()
    if not body:
        return jsonify(error="Write something first."), 400
    kind = data.get("kind") or ("link" if re.fullmatch(r"https?://\S+", body) else "text")
    if kind not in ("text", "link", "code", "markdown"):
        kind = "text"
    visibility = _visibility(data.get("visibility"))
    row = Post(owner_id=me.id, kind=kind, body=body[:10000], created=now(),
               expires_at=stamp(data.get("expires")), visibility=visibility)
    db.session.add(row)
    db.session.flush()
    if visibility == "selected":
        set_recipients("post", row.id, data.get("recipients") or [])
    if kind == "link":
        meta = fetch_link_meta(body)
        if meta:
            cached = db.session.get(LinkMeta, body)
            if cached is None:
                cached = LinkMeta(url=body)
                db.session.add(cached)
            cached.title, cached.description = meta["title"], meta["description"]
            cached.image, cached.fetched_at = meta["image"], now()
    log_activity("post", me, "post", row.id)
    db.session.commit()
    broadcast_notify(f"{me.username} shared a note")
    broadcast_change()
    return jsonify(ok=True, id=row.id)


@bp.patch("/api/posts/<int:pid>")
@login_required
def patch_post(pid):
    me = current_user()
    row = db.session.get(Post, pid)
    if not can_view(me, "post", row):
        return jsonify(error="Not found."), 404
    if not can_edit(me, row):
        return jsonify(error="Not allowed."), 403
    data = json_body(request)
    if "body" in data:
        body = str(data["body"]).strip()[:10000]
        if body:
            row.body = body
    if "pinned" in data:
        row.pinned = bool(data["pinned"])
    if "visibility" in data:
        row.visibility = _visibility(data["visibility"])
    if "recipients" in data:
        set_recipients("post", row.id, data["recipients"])
    db.session.commit()
    broadcast_change()
    return jsonify(ok=True)


@bp.delete("/api/posts/<int:pid>")
@login_required
def delete_post(pid):
    me = current_user()
    row = db.session.get(Post, pid)
    if not can_view(me, "post", row):
        return jsonify(error="Not found."), 404
    if not can_edit(me, row):
        return jsonify(error="Not allowed."), 403
    delete_item_relations("post", row.id)
    db.session.delete(row)
    log_activity("delete_post", me, "post", pid)
    db.session.commit()
    broadcast_change()
    return jsonify(ok=True)


@bp.post("/api/linkmeta")
@login_required
def link_meta_api():
    url = str(json_body(request).get("url", ""))[:1000]
    meta = fetch_link_meta(url)
    if not meta:
        return jsonify(error="Could not fetch a preview for that link."), 400
    return jsonify(meta)


@bp.post("/api/reactions")
@login_required
def toggle_reaction():
    me = current_user()
    data = json_body(request)
    kind = data.get("item_type")
    item_id = _int_or_none(data.get("item_id"))
    emoji = str(data.get("emoji", "👍"))[:16]
    if kind not in ("file", "post") or not item_id:
        return jsonify(error="Invalid item."), 400
    row = db.session.get(File if kind == "file" else Post, item_id)
    if not can_view(me, kind, row):
        return jsonify(error="Not found."), 404
    existing = Reaction.query.filter_by(item_type=kind, item_id=item_id,
                                        user_id=me.id, emoji=emoji).first()
    if existing:
        db.session.delete(existing)
    else:
        db.session.add(Reaction(item_type=kind, item_id=item_id, user_id=me.id,
                                emoji=emoji, created=now()))
    db.session.commit()
    broadcast_change()
    return jsonify(ok=True)


@bp.post("/api/comments/<item_type>/<int:item_id>")
@login_required
def add_comment(item_type, item_id):
    me = current_user()
    if item_type not in ("file", "post"):
        return jsonify(error="Invalid item."), 400
    row = db.session.get(File if item_type == "file" else Post, item_id)
    if not can_view(me, item_type, row):
        return jsonify(error="Not found."), 404
    body = str(json_body(request).get("body", "")).strip()[:2000]
    if not body:
        return jsonify(error="Write a comment first."), 400
    db.session.add(Comment(item_type=item_type, item_id=item_id, user_id=me.id,
                           body=body, created=now()))
    db.session.commit()
    broadcast_change()
    return jsonify(ok=True)


@bp.delete("/api/comments/<int:cid>")
@login_required
def delete_comment(cid):
    me = current_user()
    row = db.session.get(Comment, cid)
    if not row or (row.user_id != me.id and not me.is_admin):
        return jsonify(error="Not allowed."), 403
    db.session.delete(row)
    db.session.commit()
    broadcast_change()
    return jsonify(ok=True)


@bp.post("/api/chat")
@login_required
def post_chat():
    me = current_user()
    body = str(json_body(request).get("body", "")).strip()[:2000]
    if not body:
        return jsonify(error="Empty message."), 400
    row = Message(user_id=me.id, body=body, created=now())
    db.session.add(row)
    db.session.commit()
    payload = {"id": row.id, "user_id": me.id, "username": me.username,
               "body": body, "created": row.created}
    socketio.emit("chat:new", payload)
    return jsonify(message=payload)


@bp.put("/api/clipboard")
@login_required
def put_clipboard():
    me = current_user()
    body = str(json_body(request).get("body", ""))[:50000]
    row = db.session.get(Clipboard, me.id)
    if row is None:
        row = Clipboard(user_id=me.id, body=body, updated=now())
        db.session.add(row)
    else:
        row.body = body
        row.updated = now()
    db.session.commit()
    socketio.emit("clipboard:changed", {"body": body}, to=f"user:{me.id}")
    return jsonify(ok=True)


@bp.post("/api/seen")
@login_required
def mark_seen():
    me = current_user()
    for item in json_body(request).get("items", []):
        kind, item_id = item.get("type"), _int_or_none(item.get("id"))
        if kind in ("file", "post") and item_id:
            row = db.session.get(UserSeen, (me.id, kind, item_id))
            if row is None:
                row = UserSeen(user_id=me.id, item_type=kind, item_id=item_id)
                db.session.add(row)
            row.seen_at = now()
    db.session.commit()
    return jsonify(ok=True)


@bp.route("/api/shares", methods=["GET", "POST"])
@login_required
def shares_api():
    me = current_user()
    if request.method == "GET":
        rows = Share.query.filter_by(created_by=me.id).order_by(Share.created.desc()).all()
        shares = []
        for row in rows:
            item = db.session.get(File if row.item_type == "file" else Post, row.item_id)
            label = item.name if row.item_type == "file" and item else (item.body[:60] if item else "deleted")
            shares.append({"token": row.token, "item_type": row.item_type, "label": label,
                           "expires_at": row.expires_at, "downloads": row.downloads})
        return jsonify(shares=shares)
    data = json_body(request)
    kind = data.get("item_type")
    item_id = _int_or_none(data.get("item_id"))
    if kind not in ("file", "post") or not item_id:
        return jsonify(error="Not allowed."), 404
    row = db.session.get(File if kind == "file" else Post, item_id)
    if not can_edit(me, row):
        return jsonify(error="Not allowed."), 404
    token = secrets.token_urlsafe(18)
    password = str(data.get("password") or "")
    share = Share(token=token, item_type=kind, item_id=item_id,
                  password_hash=generate_password_hash(password) if password else None,
                  expires_at=stamp(data.get("expires")), created_by=me.id, created=now())
    db.session.add(share)
    log_activity("share_link", me, kind, item_id)
    db.session.commit()
    return jsonify(token=token, url=url_for("shares.guest_share", token=token, _external=True))


@bp.delete("/api/shares/<token>")
@login_required
def delete_share(token):
    row = db.session.get(Share, token)
    if not row or row.created_by != current_user().id:
        return jsonify(error="Not found."), 404
    db.session.delete(row)
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/api/profile")
@login_required
def profile():
    me = current_user()
    data = json_body(request)
    current = data.get("current_password")
    new = data.get("new_password")
    if new:
        if not current or not verify_password(me, current) or len(new) < 8:
            return jsonify(error="Current password is wrong or new password is too short."), 400
        me.pw = generate_password_hash(new)
    if "avatar_color" in data:
        color = str(data["avatar_color"])
        if re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            me.avatar_color = color
    log_activity("profile", me)
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/api/avatar")
@login_required
def avatar():
    me = current_user()
    image = request.files.get("avatar")
    if not image:
        return jsonify(error="No image."), 400
    import io

    from PIL import Image, UnidentifiedImageError
    try:
        with Image.open(image.stream) as source:
            source.thumbnail((160, 160))
            out = io.BytesIO()
            source.convert("RGB").save(out, "PNG")
    except (UnidentifiedImageError, OSError, ValueError):
        return jsonify(error="Invalid image."), 400
    name = secrets.token_hex(12) + ".png"
    with open(os.path.join(current_app.config["UPLOADS"], name), "wb") as handle:
        handle.write(out.getvalue())
    if me.avatar:
        old = os.path.join(current_app.config["UPLOADS"], me.avatar)
        if os.path.exists(old):
            os.remove(old)
    me.avatar = name
    db.session.commit()
    broadcast_change()
    return jsonify(ok=True)
