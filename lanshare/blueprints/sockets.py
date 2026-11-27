from flask import session
from flask_socketio import emit, join_room

from ..extensions import db, socketio
from ..models import Message, User
from ..utils import now


def _socket_user():
    uid = session.get("uid")
    return db.session.get(User, uid) if uid else None


def on_connect(auth=None):
    user = _socket_user()
    if not user or not user.is_active:
        return False
    join_room(f"user:{user.id}")


def on_chat(data):
    user = _socket_user()
    if not user or not user.is_active:
        return
    body = str((data or {}).get("body", "")).strip()[:2000]
    if not body:
        return
    row = Message(user_id=user.id, body=body, created=now())
    db.session.add(row)
    db.session.commit()
    emit("chat:new", {"id": row.id, "user_id": user.id, "username": user.username,
                      "body": body, "created": row.created}, broadcast=True)


def register_handlers():
    socketio.on_event("connect", on_connect)
    socketio.on_event("chat", on_chat)
