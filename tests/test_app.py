import io
import sqlite3

import pytest

from lanshare import create_app
from lanshare.services.expiry import purge_expired


@pytest.fixture
def app(tmp_path):
    overrides = {
        "BASE": str(tmp_path),
        "UPLOADS": str(tmp_path / "uploads"),
        "THUMBS": str(tmp_path / "uploads" / ".thumbs"),
        "TEMP": str(tmp_path / "uploads" / ".parts"),
        "DB": str(tmp_path / "test.db"),
        "KEY_FILE": str(tmp_path / ".secret_key"),
        "SECRET_KEY": "test-secret",
        "TESTING": True,
        "ZEROCONF": False,
        "MAX_CONTENT_LENGTH": 10 * 1024 * 1024,
        "CHUNK_SIZE": 1024,
        "PORT": 5000,
    }
    return create_app(overrides)


@pytest.fixture
def client(app):
    return app.test_client()


def token(client):
    return client.get("/api/csrf").get_json()["token"]


def json_request(client, url, payload=None, method="POST"):
    return client.open(url, method=method, json=payload or {},
                       headers={"X-CSRF-Token": token(client)})


def register(client, username, password="password123", invite=None):
    data = {"username": username, "password": password, "csrf_token": token(client)}
    if invite is not None:
        data["invite_code"] = invite
    return client.post("/register", data=data)


def login(client, username, password="password123"):
    return client.post("/login", data={"username": username, "password": password,
                                       "csrf_token": token(client)})


def upload(client, name="hello.txt", content=b"hello", **extra):
    data = {"files": (io.BytesIO(content), name), "csrf_token": token(client)}
    data.update(extra)
    return client.post("/api/files", data=data, content_type="multipart/form-data")


def make_users(app):
    alice = app.test_client()
    bob = app.test_client()
    register(alice, "alice")
    register(bob, "bob")
    with sqlite3.connect(app.config["DB"]) as conn:
        conn.row_factory = sqlite3.Row
        bob_id = conn.execute("SELECT id FROM users WHERE username='bob'").fetchone()["id"]
        conn.execute("UPDATE users SET status='active' WHERE username='bob'")
        conn.commit()
    login(bob, "bob")
    return alice, bob, bob_id


def test_first_user_is_admin_and_second_needs_approval(app):
    first = app.test_client()
    second = app.test_client()
    assert register(first, "alice").status_code == 302
    me = first.get("/api/state").get_json()["me"]
    assert me["admin"] is True
    response = register(second, "bob")
    assert response.status_code == 200
    assert b"admin approval" in response.data
    assert second.get("/api/state").status_code == 401
    assert login(second, "bob").status_code == 200
    assert b"approval" in login(second, "bob").data


def test_csrf_required(app):
    client = app.test_client()
    register(client, "alice")
    assert client.post("/api/posts", json={"body": "no token"}).status_code == 403
    assert json_request(client, "/api/posts", {"body": "with token"}).status_code == 200


def test_upload_download_and_counters(app):
    client = app.test_client()
    register(client, "alice")
    assert upload(client, "notes.txt", b"file body").status_code == 200
    state = client.get("/api/state").get_json()
    assert len(state["files"]) == 1
    fid = state["files"][0]["id"]
    response = client.get(f"/files/{fid}")
    assert response.status_code == 200
    assert response.data == b"file body"
    assert client.get("/api/state").get_json()["files"][0]["downloads"] == 1


def test_private_files_and_selected_recipients(app):
    alice, bob, bob_id = make_users(app)
    assert upload(alice, "secret.txt", b"secret", visibility="private").status_code == 200
    alice_state = alice.get("/api/state").get_json()
    fid = alice_state["files"][0]["id"]
    assert bob.get(f"/files/{fid}").status_code == 404
    assert bob.get("/api/state").get_json()["files"] == []

    upload(alice, "shared.txt", b"shared", visibility="selected", recipients=[str(bob_id)])
    bob_state = bob.get("/api/state").get_json()
    assert [f["name"] for f in bob_state["files"]] == ["shared.txt"]


def test_folders_tags_and_zip(app):
    client = app.test_client()
    register(client, "alice")
    assert json_request(client, "/api/folders", {"name": "Work"}).status_code == 200
    assert json_request(client, "/api/tags", {"name": "Docs"}).status_code == 200
    upload(client, "a.txt", b"aaa")
    upload(client, "b.txt", b"bbb")
    state = client.get("/api/state").get_json()
    fid = state["files"][0]["id"]
    folder_id = state["folders"][0]["id"]
    assert json_request(client, f"/api/files/{fid}", {"folder_id": folder_id},
                        method="PATCH").status_code == 200
    assert json_request(client, f"/api/files/{fid}/tags", {"tags": ["Docs"]}).status_code == 200
    state = client.get("/api/state").get_json()
    assert state["files"][0]["folder"] == "Work"
    assert state["file_tags"][0]["name"] == "Docs"
    ids = ",".join(str(f["id"]) for f in state["files"])
    archive = client.get(f"/api/files/zip?ids={ids}")
    assert archive.status_code == 200
    assert archive.data[:2] == b"PK"


def test_chunked_upload(app):
    client = app.test_client()
    register(client, "alice")
    payload = b"x" * 2048
    init = json_request(client, "/api/uploads/init", {"name": "big.bin", "size": len(payload)})
    assert init.status_code == 200
    info = init.get_json()
    assert info["chunk_size"] == 1024
    sid = info["id"]
    offset = info["offset"]
    while offset < len(payload):
        chunk = payload[offset:offset + info["chunk_size"]]
        response = client.put(f"/api/uploads/{sid}", data=chunk,
                              headers={"X-CSRF-Token": token(client),
                                       "Content-Type": "application/octet-stream"})
        assert response.status_code == 200
        offset = response.get_json()["received"]
    done = json_request(client, f"/api/uploads/{sid}/complete")
    assert done.status_code == 200
    state = client.get("/api/state").get_json()
    assert state["files"][0]["name"] == "big.bin"
    fid = state["files"][0]["id"]
    assert client.get(f"/files/{fid}").data == payload


def test_chunked_upload_resume(app):
    client = app.test_client()
    register(client, "alice")
    payload = b"y" * 1024
    first = json_request(client, "/api/uploads/init", {"name": "resume.bin", "size": len(payload)}).get_json()
    client.put(f"/api/uploads/{first['id']}", data=payload[:400],
               headers={"X-CSRF-Token": token(client), "Content-Type": "application/octet-stream"})
    again = json_request(client, "/api/uploads/init",
                         {"name": "resume.bin", "size": len(payload), "session_id": first["id"]})
    assert again.get_json()["offset"] == 400


def test_posts_reactions_comments_and_pinning(app):
    client = app.test_client()
    register(client, "alice")
    assert json_request(client, "/api/posts", {"body": "hello"}).status_code == 200
    state = client.get("/api/state").get_json()
    pid = state["posts"][0]["id"]
    assert json_request(client, "/api/reactions", {"item_type": "post", "item_id": pid}).status_code == 200
    assert json_request(client, f"/api/comments/post/{pid}", {"body": "nice"}).status_code == 200
    state = client.get("/api/state").get_json()
    assert len(state["reactions"]) == 1
    assert state["comments"][0]["body"] == "nice"
    cid = state["comments"][0]["id"]
    assert json_request(client, f"/api/comments/{cid}", method="DELETE").status_code == 200
    assert json_request(client, f"/api/posts/{pid}", {"pinned": 1}, method="PATCH").status_code == 200
    assert client.get("/api/state").get_json()["posts"][0]["pinned"] == 1


def test_clipboard_chat_and_seen(app):
    client = app.test_client()
    register(client, "alice")
    assert json_request(client, "/api/clipboard", {"body": "synced"}, method="PUT").status_code == 200
    assert json_request(client, "/api/chat", {"body": "hi"}).status_code == 200
    state = client.get("/api/state").get_json()
    assert state["clipboard"] == "synced"
    assert state["messages"][0]["body"] == "hi"
    upload(client, "new.txt", b"new")
    state = client.get("/api/state").get_json()
    fid = state["files"][0]["id"]
    assert fid in state["unseen"]["file"]
    assert json_request(client, "/api/seen", {"items": [{"type": "file", "id": fid}]}).status_code == 200
    assert fid not in client.get("/api/state").get_json()["unseen"]["file"]


def test_expiry_purges_files_and_posts(app):
    client = app.test_client()
    register(client, "alice")
    upload(client, "old.txt", b"old", expires="3600")
    json_request(client, "/api/posts", {"body": "old note", "expires": "3600"})
    with sqlite3.connect(app.config["DB"]) as conn:
        conn.execute("UPDATE files SET expires_at='2000-01-01T00:00:00'")
        conn.execute("UPDATE posts SET expires_at='2000-01-01T00:00:00'")
        conn.commit()
    assert purge_expired(app) == 2
    state = client.get("/api/state").get_json()
    assert state["files"] == [] and state["posts"] == []


def test_guest_share_password_and_escaping(app):
    client = app.test_client()
    register(client, "alice")
    json_request(client, "/api/posts", {"body": "<script>alert(1)</script>"})
    pid = client.get("/api/state").get_json()["posts"][0]["id"]
    share = json_request(client, "/api/shares", {"item_type": "post", "item_id": pid,
                                                 "password": "open-sesame", "expires": "3600"})
    assert share.status_code == 200
    share_token = share.get_json()["token"]
    guest = app.test_client()
    assert b"password" in guest.get(f"/s/{share_token}").data.lower()
    assert b"Wrong password" in guest.post(f"/s/{share_token}", data={"password": "nope", "csrf_token": token(guest)}).data
    unlocked = guest.post(f"/s/{share_token}", data={"password": "open-sesame", "csrf_token": token(guest)})
    assert unlocked.status_code == 200
    assert b"&lt;script&gt;" in unlocked.data
    assert b"<script>alert(1)</script>" not in unlocked.data


def test_link_preview_blocks_private_hosts(app):
    client = app.test_client()
    register(client, "alice")
    assert json_request(client, "/api/linkmeta", {"url": "http://127.0.0.1:5000/"}).status_code == 400
    assert json_request(client, "/api/linkmeta", {"url": "file:///etc/passwd"}).status_code == 400


def test_invite_code_and_admin_management(app):
    client = app.test_client()
    register(client, "alice")
    assert json_request(client, "/api/admin/settings", {"invite_code": "letmein"}).status_code == 200
    stranger = app.test_client()
    bad = register(stranger, "carol")
    assert b"Invalid invite code" in bad.data
    good = register(stranger, "carol", invite="letmein")
    assert b"admin approval" in good.data
    with sqlite3.connect(app.config["DB"]) as conn:
        uid = conn.execute("SELECT id FROM users WHERE username='carol'").fetchone()[0]
    assert json_request(client, f"/api/admin/users/{uid}", {"status": "active"},
                        method="PATCH").status_code == 200
    assert login(stranger, "carol").status_code == 302
    reset = json_request(client, f"/api/admin/users/{uid}/reset")
    password = reset.get_json()["password"]
    fresh = app.test_client()
    assert login(fresh, "carol", password).status_code == 302


def test_quota_enforced(app):
    client = app.test_client()
    register(client, "alice")
    with sqlite3.connect(app.config["DB"]) as conn:
        conn.execute("UPDATE users SET quota_bytes=5")
        conn.commit()
    assert upload(client, "big.txt", b"way more than five").status_code == 413
    assert upload(client, "ok.txt", b"12345").status_code == 200


def test_login_throttle(app):
    client = app.test_client()
    register(client, "alice")
    other = app.test_client()
    for _ in range(5):
        other.post("/login", data={"username": "alice", "password": "wrong",
                                   "csrf_token": token(other)})
    locked = other.post("/login", data={"username": "alice", "password": "password123",
                                        "csrf_token": token(other)})
    assert b"Too many attempts" in locked.data


def test_qr_and_theme_assets(app):
    client = app.test_client()
    response = client.get("/qr.png")
    assert response.status_code == 200
    assert response.data[:8] == b"\x89PNG\r\n\x1a\n"
    register(client, "alice")
    page = client.get("/")
    assert b"app.css" in page.data
    assert b"cdn.jsdelivr" not in page.data
