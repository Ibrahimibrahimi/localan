import logging
import threading

from lanshare import create_app
from lanshare.extensions import socketio
from lanshare.services.discovery import start_mdns
from lanshare.services.expiry import purge_expired
from lanshare.utils import lan_ip

app = create_app()
logger = logging.getLogger("lanshare")


def main():
    port = app.config["PORT"]
    url = app.config["LAN_URL"] or f"http://{lan_ip()}:{port}"
    stop = threading.Event()

    def sweep():
        while not stop.wait(60):
            try:
                purge_expired(app)
            except Exception:
                logger.exception("expiry sweep failed")

    threading.Thread(target=sweep, daemon=True).start()
    discovery = start_mdns(port, app.config["ZEROCONF"])
    print(f"\n  LanShare is running.\n  On this computer:  http://localhost:{port}"
          f"\n  On your network:   {url}\n  LAN name:          http://lanshare.local:{port}"
          f" (if mDNS works on your device)\n")
    try:
        socketio.run(app, host="0.0.0.0", port=port, allow_unsafe_werkzeug=True)
    finally:
        stop.set()
        if discovery:
            discovery.unregister_all_services()
            discovery.close()


if __name__ == "__main__":
    main()
