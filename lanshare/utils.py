import os
import socket
from datetime import datetime, timedelta


def now():
    return datetime.now().isoformat(timespec="seconds")


def stamp(seconds):
    if not seconds:
        return None
    try:
        return (datetime.now() + timedelta(seconds=int(seconds))).isoformat(timespec="seconds")
    except (TypeError, ValueError):
        return None


def lan_ip():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def upload_size(storage):
    try:
        return os.fstat(storage.stream.fileno()).st_size
    except (OSError, AttributeError, ValueError):
        return storage.content_length or 0


def json_body(request):
    value = request.get_json(silent=True)
    return value if isinstance(value, dict) else {}
