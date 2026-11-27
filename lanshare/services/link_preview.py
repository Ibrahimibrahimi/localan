import contextlib
import ipaddress
import socket
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _MetaParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self.description = ""
        self.image = ""
        self.in_title = False
        self.title_done = False

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == "title":
            self.in_title = True
        elif tag == "meta":
            prop = (data.get("property") or data.get("name") or "").lower()
            content = data.get("content") or ""
            if prop in ("og:title", "twitter:title") and not self.title:
                self.title = content
            elif prop in ("og:description", "description", "twitter:description") and not self.description:
                self.description = content
            elif prop in ("og:image", "twitter:image") and not self.image:
                self.image = content

    def handle_data(self, data):
        if self.in_title and not self.title_done:
            self.title += data.strip()

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
            self.title_done = True


def _public_host(hostname, port):
    try:
        infos = socket.getaddrinfo(hostname, port)
    except OSError:
        return False
    for info in infos:
        try:
            address = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if not address.is_global:
            return False
    return True


def fetch_link_meta(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if not _public_host(parsed.hostname, port):
        return None
    request_obj = urllib.request.Request(url, headers={"User-Agent": "LanShare/1.0"})
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(request_obj, timeout=4) as response:
            raw = response.read(262144)
            final_url = response.geturl()
            charset = response.headers.get_content_charset() or "utf-8"
    except (urllib.error.URLError, OSError, ValueError):
        return None
    parser = _MetaParser()
    with contextlib.suppress(Exception):
        parser.feed(raw.decode(charset, "replace"))
    if parser.image:
        parser.image = urllib.parse.urljoin(final_url, parser.image)
    return {
        "title": parser.title[:300],
        "description": parser.description[:500],
        "image": parser.image[:1000],
    }
