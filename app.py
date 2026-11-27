import os, re, socket, sqlite3, uuid, secrets
from datetime import datetime
from functools import wraps
from flask import (Flask, g, jsonify, redirect, render_template, request,
                   send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE = os.path.dirname(os.path.abspath(__file__))
UPLOADS = os.path.join(BASE, "uploads")
DB = os.path.join(BASE, "lanshare.db")
KEY_FILE = os.path.join(BASE, ".secret_key")
os.makedirs(UPLOADS, exist_ok=True)

if not os.path.exists(KEY_FILE):
    with open(KEY_FILE, "w") as f:
        f.write(secrets.token_hex(32))

app = Flask(__name__)
app.secret_key = open(KEY_FILE).read()
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 ** 3  # 4 GB per request

# ---------- database ----------
def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d:
        d.close()

def init_db():
    with sqlite3.connect(DB) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
            pw TEXT NOT NULL, is_admin INTEGER DEFAULT 0, created TEXT);
        CREATE TABLE IF NOT EXISTS files(
            id INTEGER PRIMARY KEY, stored TEXT, name TEXT, size INTEGER,
            owner_id INTEGER, created TEXT);
        CREATE TABLE IF NOT EXISTS posts(
            id INTEGER PRIMARY KEY, owner_id INTEGER, kind TEXT,
            body TEXT, created TEXT);
        """)

def now():
    return datetime.now().isoformat(timespec="seconds")

# ---------- auth ----------
def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    return db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()

def login_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not current_user():
            if request.path.startswith("/api/"):
                return jsonify(error="Please sign in again."), 401
            return redirect(url_for("login"))
        return f(*a, **kw)
    return wrapper

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        u = db().execute("SELECT * FROM users WHERE username=?",
                         (request.form["username"].strip().lower(),)).fetchone()
        if u and check_password_hash(u["pw"], request.form["password"]):
            session["uid"] = u["id"]
            return redirect(url_for("index"))
        error = "Wrong username or password."
    return render_template("auth.html", mode="login", error=error)

@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        name = request.form["username"].strip().lower()
        pw = request.form["password"]
        if not re.fullmatch(r"[a-z0-9_]{3,20}", name):
            error = "Username must be 3–20 letters, numbers or underscores."
        elif len(pw) < 6:
            error = "Password needs at least 6 characters."
        else:
            first = db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
            try:
                cur = db().execute(
                    "INSERT INTO users(username,pw,is_admin,created) VALUES(?,?,?,?)",
                    (name, generate_password_hash(pw), int(first), now()))
                db().commit()
                session["uid"] = cur.lastrowid
                return redirect(url_for("index"))
            except sqlite3.IntegrityError:
                error = "That username is taken."
    return render_template("auth.html", mode="register", error=error)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ---------- pages ----------
@app.route("/")
@login_required
def index():
    return render_template("dashboard.html", me=current_user())

# ---------- API ----------
@app.route("/api/state")
@login_required
def state():
    me = current_user()
    files = db().execute("""SELECT f.id,f.name,f.size,f.created,f.owner_id,u.username owner
        FROM files f JOIN users u ON u.id=f.owner_id ORDER BY f.id DESC""").fetchall()
    posts = db().execute("""SELECT p.id,p.kind,p.body,p.created,p.owner_id,u.username owner
        FROM posts p JOIN users u ON u.id=p.owner_id ORDER BY p.id DESC LIMIT 200""").fetchall()
    users = db().execute("SELECT username,is_admin FROM users ORDER BY id").fetchall()
    return jsonify(me=dict(id=me["id"], username=me["username"], admin=bool(me["is_admin"])),
                   files=[dict(r) for r in files], posts=[dict(r) for r in posts],
                   users=[dict(r) for r in users])

@app.route("/api/files", methods=["POST"])
@login_required
def upload():
    me, saved = current_user(), 0
    for f in request.files.getlist("files"):
        name = secure_filename(f.filename) or "file"
        stored = uuid.uuid4().hex
        path = os.path.join(UPLOADS, stored)
        f.save(path)
        db().execute("INSERT INTO files(stored,name,size,owner_id,created) VALUES(?,?,?,?,?)",
                     (stored, name, os.path.getsize(path), me["id"], now()))
        saved += 1
    db().commit()
    return jsonify(saved=saved)

@app.route("/files/<int:fid>")
@login_required
def download(fid):
    r = db().execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
    if not r:
        return "Not found", 404
    return send_from_directory(UPLOADS, r["stored"], as_attachment=True,
                               download_name=r["name"])

def owner_or_admin(row):
    me = current_user()
    return row and (row["owner_id"] == me["id"] or me["is_admin"])

@app.route("/api/files/<int:fid>", methods=["DELETE"])
@login_required
def delete_file(fid):
    r = db().execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone()
    if not owner_or_admin(r):
        return jsonify(error="You can only delete your own files."), 403
    try:
        os.remove(os.path.join(UPLOADS, r["stored"]))
    except FileNotFoundError:
        pass
    db().execute("DELETE FROM files WHERE id=?", (fid,))
    db().commit()
    return jsonify(ok=True)

@app.route("/api/posts", methods=["POST"])
@login_required
def add_post():
    body = (request.json or {}).get("body", "").strip()
    if not body:
        return jsonify(error="Write something first."), 400
    kind = "link" if re.fullmatch(r"https?://\S+", body) else "text"
    db().execute("INSERT INTO posts(owner_id,kind,body,created) VALUES(?,?,?,?)",
                 (current_user()["id"], kind, body[:5000], now()))
    db().commit()
    return jsonify(ok=True)

@app.route("/api/posts/<int:pid>", methods=["DELETE"])
@login_required
def delete_post(pid):
    r = db().execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
    if not owner_or_admin(r):
        return jsonify(error="You can only delete your own posts."), 403
    db().execute("DELETE FROM posts WHERE id=?", (pid,))
    db().commit()
    return jsonify(ok=True)

# ---------- run ----------
def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()

if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 5000))
    print(f"\n  LanShare is running.\n  On this computer:  http://localhost:{port}"
          f"\n  On your network:   http://{lan_ip()}:{port}\n")
    app.run(host="0.0.0.0", port=port, threaded=True)
