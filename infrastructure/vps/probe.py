"""End-to-end HTTPS and WSS check using only loopback with SNI and certificate validation."""
import base64
import hashlib
import http.client
import json
import secrets
import socket
import ssl
import uuid


def verify(host, port=443, ca=None):
    ctx = ssl.create_default_context(cafile=ca)
    authority = host if port == 443 else f"{host}:{port}"

    def connect():
        raw = socket.create_connection(("127.0.0.1", port), timeout=12)
        return ctx.wrap_socket(raw, server_hostname=host)

    def request(method, path, expected, token=None, body=None):
        headers = {"Host": authority, "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        client = http.client.HTTPConnection(host, port)
        try:
            client.sock = connect()
            client.request(method, path, None if body is None else json.dumps(body).encode(), headers)
            response = client.getresponse()
            data = response.read(1024 * 1024)
            if response.status != expected:
                raise RuntimeError(f"{method} {path} returned {response.status} instead of {expected}")
            return json.loads(data) if data and expected < 300 else None
        finally:
            client.close()

    for path in ("/actuator/health", "/api/knowledge/search", "/api/knowledge/sources/check",
                 "/api/ai/tools/latest", "/v1/embed", "/api/tags", "/health", "/"):
        request("GET", path, 404)
    request("GET", "/api/auth/me", 401)
    auth = {"email": uuid.uuid4().hex + "@example.test", "password": secrets.token_urlsafe(24)}
    account = request("POST", "/api/auth/register", 201, body=dict(auth, displayName="VPS test"))
    token = request("POST", "/api/auth/login", 200, body=auth)["access_token"]
    try:
        if request("GET", "/api/auth/me", 200, token)["user_id"] != account["user_id"]:
            raise RuntimeError("Session user mismatch")
        profile = request("POST", "/api/profiles", 201, token, {"fullName": "VPS test"})["profile_id"]
        key = base64.b64encode(secrets.token_bytes(16)).decode()
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        with connect() as sock, sock.makefile("rb") as stream:
            sock.sendall((f"GET /ws/profiles/{profile} HTTP/1.1\r\nHost: {authority}\r\n"
                          "Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
                          f"Sec-WebSocket-Key: {key}\r\nAuthorization: Bearer {token}\r\n\r\n").encode())
            if stream.readline(1024).split()[1] != b"101":
                raise RuntimeError("WSS upgrade failed")
            if http.client.parse_headers(stream).get("Sec-WebSocket-Accept") != accept:
                raise RuntimeError("Invalid WSS handshake")
            opcode, count = stream.read(2)
            if opcode != 129 or count >= 127:
                raise RuntimeError("Unexpected first WSS frame")
            if count == 126:
                count = int.from_bytes(stream.read(2), "big")
            first = json.loads(stream.read(count))
            if (first["profile_id"] != profile or first["type"] != "monitoring"
                    or first["data"]["live_measurement"] is not None):
                raise RuntimeError("Unexpected monitoring state")
            sock.sendall(b"\x88\x80" + secrets.token_bytes(4))
    finally:
        request("POST", "/api/auth/logout", 204, token)
    request("GET", "/api/auth/me", 401, token)
    return {"private_paths_blocked": 8, "authenticated_profile": True,
            "wss_first_monitoring_frame": True, "logout_revokes_session": True}
