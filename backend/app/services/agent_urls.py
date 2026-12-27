import socket
from urllib.parse import urlsplit

from flask import current_app, request


LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _normalize_host(value):
    host = str(value or "").strip().lower()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    return host


def is_loopback_host(value):
    return _normalize_host(value) in LOOPBACK_HOSTS


def server_uses_loopback_agent_url(server):
    if server is None:
        return False
    return server.connection_type == "local" or is_loopback_host(server.ip_address)


def _request_port():
    try:
        parsed = urlsplit(f"//{request.host}")
        if parsed.port:
            return parsed.port
    except ValueError:
        pass
    configured = current_app.config.get("PORT")
    try:
        if configured:
            return int(configured)
    except (TypeError, ValueError):
        pass
    try:
        return int(request.environ.get("SERVER_PORT") or 5000)
    except (TypeError, ValueError):
        return 5000


def local_agent_base_url():
    configured = str(current_app.config.get("LOCAL_AGENT_BASE_URL", "") or "").strip()
    if configured:
        return configured.rstrip("/")
    return f"http://127.0.0.1:{_request_port()}"


def detect_local_ip_for_target(target_host):
    """Find the local interface IP used to route to the selected target server."""
    host = _normalize_host(target_host)
    if not host or is_loopback_host(host):
        return None
    try:
        addresses = socket.getaddrinfo(host, 9, type=socket.SOCK_DGRAM)
    except OSError:
        return None
    for family, socktype, proto, _, sockaddr in addresses:
        if family not in (socket.AF_INET, socket.AF_INET6):
            continue
        try:
            with socket.socket(family, socktype, proto) as sock:
                sock.settimeout(0.5)
                sock.connect(sockaddr)
                local_ip = sock.getsockname()[0]
        except OSError:
            continue
        if local_ip and not is_loopback_host(local_ip) and local_ip not in ("0.0.0.0", "::"):
            return local_ip
    return None


def _format_url_host(host):
    return f"[{host}]" if ":" in str(host) else str(host)


def resolve_agent_base_url(server=None):
    """Return the backend URL that the selected target server should call.

    The URL is always the monitoring platform address, never the target
    server's own IP. For remote servers:
    1. PUBLIC_BASE_URL wins when configured.
    2. If the browser already used a non-loopback address, use that address.
    3. Otherwise choose the local NIC IP routed to the target server IP so the
       install command and package automatically adapt to each server/network.
    4. Local/loopback servers always use 127.0.0.1.
    """
    if server_uses_loopback_agent_url(server):
        return local_agent_base_url()
    configured = str(current_app.config.get("PUBLIC_BASE_URL", "") or "").strip()
    if configured:
        return configured.rstrip("/")

    request_url = request.host_url.rstrip("/")
    request_host = urlsplit(request_url).hostname
    if request_host and not is_loopback_host(request_host):
        return request_url

    local_ip = detect_local_ip_for_target(getattr(server, "ip_address", None))
    if local_ip:
        return f"http://{_format_url_host(local_ip)}:{_request_port()}"
    return request_url
