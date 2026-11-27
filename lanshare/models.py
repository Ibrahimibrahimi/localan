from .extensions import db

file_tags = db.Table(
    "file_tags",
    db.Column("file_id", db.Integer, db.ForeignKey("files.id"), primary_key=True),
    db.Column("tag_id", db.Integer, db.ForeignKey("tags.id"), primary_key=True),
)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(20), unique=True, nullable=False, index=True)
    pw = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    status = db.Column(db.String(16), default="active", nullable=False)
    quota_bytes = db.Column(db.BigInteger, default=0, nullable=False)
    avatar_color = db.Column(db.String(7))
    avatar = db.Column(db.String(64))
    created = db.Column(db.String(32))

    files = db.relationship("File", back_populates="owner", cascade="all, delete-orphan")
    posts = db.relationship("Post", back_populates="owner", cascade="all, delete-orphan")
    folders = db.relationship("Folder", back_populates="owner", cascade="all, delete-orphan")
    tags = db.relationship("Tag", back_populates="owner", cascade="all, delete-orphan")
    messages = db.relationship("Message", back_populates="user", cascade="all, delete-orphan")

    @property
    def is_active(self):
        return self.status == "active"

    def __repr__(self):
        return f"<User {self.username}>"


class File(db.Model):
    __tablename__ = "files"

    id = db.Column(db.Integer, primary_key=True)
    stored = db.Column(db.String(64), unique=True, nullable=False)
    name = db.Column(db.String(255), nullable=False)
    size = db.Column(db.BigInteger, nullable=False, default=0)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    created = db.Column(db.String(32))
    folder_id = db.Column(db.Integer, db.ForeignKey("folders.id"), index=True)
    expires_at = db.Column(db.String(32))
    downloads = db.Column(db.Integer, default=0, nullable=False)
    visibility = db.Column(db.String(16), default="public", nullable=False)

    owner = db.relationship("User", back_populates="files")
    folder = db.relationship("Folder", back_populates="files")
    tags = db.relationship("Tag", secondary=file_tags, back_populates="files", lazy="selectin")

    def __repr__(self):
        return f"<File {self.name}>"


class Post(db.Model):
    __tablename__ = "posts"

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    kind = db.Column(db.String(16), default="text", nullable=False)
    body = db.Column(db.Text, nullable=False)
    created = db.Column(db.String(32))
    pinned = db.Column(db.Boolean, default=False, nullable=False)
    expires_at = db.Column(db.String(32))
    visibility = db.Column(db.String(16), default="public", nullable=False)

    owner = db.relationship("User", back_populates="posts")

    def __repr__(self):
        return f"<Post {self.id}>"


class Folder(db.Model):
    __tablename__ = "folders"
    __table_args__ = (db.UniqueConstraint("owner_id", "name", name="uq_folder_owner_name"),)

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    created = db.Column(db.String(32))

    owner = db.relationship("User", back_populates="folders")
    files = db.relationship("File", back_populates="folder")


class Tag(db.Model):
    __tablename__ = "tags"
    __table_args__ = (db.UniqueConstraint("owner_id", "name", name="uq_tag_owner_name"),)

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    name = db.Column(db.String(40), nullable=False)

    owner = db.relationship("User", back_populates="tags")
    files = db.relationship("File", secondary=file_tags, back_populates="tags")


class Recipient(db.Model):
    __tablename__ = "item_recipients"

    item_type = db.Column(db.String(8), primary_key=True)
    item_id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, primary_key=True, index=True)


class Reaction(db.Model):
    __tablename__ = "reactions"

    item_type = db.Column(db.String(8), primary_key=True)
    item_id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, primary_key=True)
    emoji = db.Column(db.String(16), primary_key=True)
    created = db.Column(db.String(32))


class Comment(db.Model):
    __tablename__ = "comments"

    id = db.Column(db.Integer, primary_key=True)
    item_type = db.Column(db.String(8), nullable=False, index=True)
    item_id = db.Column(db.Integer, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created = db.Column(db.String(32))

    owner = db.relationship("User")


class Message(db.Model):
    __tablename__ = "messages"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created = db.Column(db.String(32))

    user = db.relationship("User", back_populates="messages")


class Clipboard(db.Model):
    __tablename__ = "clipboards"

    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    body = db.Column(db.Text, nullable=False)
    updated = db.Column(db.String(32))


class LinkMeta(db.Model):
    __tablename__ = "link_meta"

    url = db.Column(db.String(1000), primary_key=True)
    title = db.Column(db.String(300))
    description = db.Column(db.String(500))
    image = db.Column(db.String(1000))
    fetched_at = db.Column(db.String(32))


class UploadSession(db.Model):
    __tablename__ = "upload_sessions"

    id = db.Column(db.String(32), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    name = db.Column(db.String(255), nullable=False)
    size = db.Column(db.BigInteger, nullable=False)
    chunk_size = db.Column(db.Integer, nullable=False)
    received = db.Column(db.BigInteger, default=0, nullable=False)
    stored = db.Column(db.String(64), nullable=False)
    folder_id = db.Column(db.Integer)
    expires_at = db.Column(db.String(32))
    created = db.Column(db.String(32))
    status = db.Column(db.String(16), default="open", nullable=False)


class Activity(db.Model):
    __tablename__ = "activity"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    action = db.Column(db.String(40), nullable=False)
    item_type = db.Column(db.String(16))
    item_id = db.Column(db.Integer)
    detail = db.Column(db.String(500))
    created = db.Column(db.String(32), index=True)

    user = db.relationship("User")


class Share(db.Model):
    __tablename__ = "shares"

    token = db.Column(db.String(32), primary_key=True)
    item_type = db.Column(db.String(8), nullable=False)
    item_id = db.Column(db.Integer, nullable=False)
    password_hash = db.Column(db.String(255))
    expires_at = db.Column(db.String(32))
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created = db.Column(db.String(32))
    downloads = db.Column(db.Integer, default=0, nullable=False)

    creator = db.relationship("User")


class LoginAttempt(db.Model):
    __tablename__ = "login_attempts"

    username = db.Column(db.String(20), primary_key=True)
    failures = db.Column(db.Integer, default=0)
    locked_until = db.Column(db.String(32))


class UserSeen(db.Model):
    __tablename__ = "user_seen"

    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    item_type = db.Column(db.String(8), primary_key=True)
    item_id = db.Column(db.Integer, primary_key=True)
    seen_at = db.Column(db.String(32))


class Setting(db.Model):
    __tablename__ = "settings"

    key = db.Column(db.String(40), primary_key=True)
    value = db.Column(db.String(500))
