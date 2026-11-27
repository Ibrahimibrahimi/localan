import socket

from ..utils import lan_ip


def start_mdns(port, enabled=True):
    if not enabled:
        return None
    try:
        from zeroconf import ServiceInfo, Zeroconf

        info = ServiceInfo(
            "_http._tcp.local.",
            "lanshare._http._tcp.local.",
            addresses=[socket.inet_aton(lan_ip())],
            port=port,
            properties={"path": "/"},
            server="lanshare.local.",
        )
        zeroconf = Zeroconf()
        zeroconf.register_service(info)
        return zeroconf
    except Exception:  # noqa: BLE001 - discovery must never block startup
        return None
