#!/usr/bin/env python3
"""First-time XiaoZhi WebSocket client binding for your own Mini 2.

Standard-library only. Does not connect to, flash, or configure the speaker.
Never logs OTA responses (they can contain account credentials).
"""
import argparse
import getpass
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid

HOME = Path.home()
IDENTITY = HOME / "xiaozhi_identity.json"
FIRST = HOME / "xiaozhi_test.json"
SECOND = HOME / "xiaozhi_response.json"
DEFAULT_OTA = "https://api.tenclass.net/xiaozhi/ota/"


def fail(message):
    raise ValueError(message)


def device_mac(value):
    value = value.strip().lower().replace("-", ":")
    if not re.fullmatch(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}", value):
        fail("MAC must have six hexadecimal pairs separated by colons")
    first = int(value[:2], 16)
    if first & 1:
        fail("multicast MAC is not a device address")
    if value == "00:00:00:00:00:00":
        fail("empty MAC is not valid")
    return value


def safe_path(path):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        fail("unsafe local configuration path: " + path.name)
    if path.exists() and (path.stat().st_mode & 0o077):
        fail("private configuration has overly broad permissions: " + path.name)


def write_new(path, obj):
    safe_path(path)
    if path.exists():
        fail("existing configuration left untouched: " + path.name)
    data = (json.dumps(obj, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as out:
        out.write(data)
    os.chmod(path, 0o600)


def identity():
    safe_path(IDENTITY)
    if not IDENTITY.is_file():
        fail("first run --init to create a private client identity")
    obj = json.loads(IDENTITY.read_text())
    mac = device_mac(obj["mac"])
    ident = str(uuid.UUID(obj["uuid"]))
    if uuid.UUID(ident).version != 4:
        fail("expected a v4 client UUID")
    return {"mac": mac, "uuid": ident}


def init():
    if IDENTITY.exists() or IDENTITY.is_symlink():
        fail("identity already exists; keep the same identity for this client")
    try:
        mac = device_mac(input("Own Mini 2 MAC from your router (not a token): "))
    except EOFError:
        fail("interactive input required")
    write_new(IDENTITY, {"mac": mac, "uuid": str(uuid.uuid4())})
    print("IDENTITY_CREATED; run --start next")


def ota_endpoint(value):
    uri = urllib.parse.urlsplit(value)
    try:
        port = uri.port  # force rejection of malformed :port values
    except ValueError:
        fail("invalid OTA server port")
    if (uri.scheme != "https" or not uri.hostname or uri.username or uri.password
            or uri.query or uri.fragment or not uri.path.endswith("/")
            or (port is not None and not 1 <= port <= 65535)):
        fail("OTA endpoint must be an HTTPS URL ending in / with no credentials or query")
    return value


def headers(ident):
    return {
        "Content-Type": "application/json",
        "Device-Id": ident["mac"],
        "Client-Id": ident["uuid"],
        "User-Agent": "jacob-mini2/1.0.0",
        "Accept-Language": "ru-RU",
        "Activation-Version": "1",
    }


def ota_body(ident):
    # This is a custom Linux client, NOT ESP32 firmware: no invented ESP32 chip/flash data.
    return {
        "version": 2, "language": "ru-RU",
        "mac_address": ident["mac"], "uuid": ident["uuid"],
        "application": {"name": "jacob-mini2", "version": "1.0.0"},
        "board": {"type": "jacob-mini2", "name": "jacob-mini2",
                  "manufacturer": "community"},
        "protocol": {"features": {"mcp": True, "aec": False}},
    }


def post_json(endpoint, ident, obj):
    payload = json.dumps(obj, separators=(",", ":")).encode()
    req = urllib.request.Request(endpoint, data=payload, headers=headers(ident), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            if urllib.parse.urlsplit(res.geturl()).scheme != "https":
                fail("redirect to non-HTTPS endpoint refused")
            status = res.status
            raw = res.read(65537)
    except urllib.error.HTTPError as error:
        # Never output response body, headers, or credentials.
        fail("XiaoZhi HTTP status " + str(error.code))
    except urllib.error.URLError:
        fail("could not reach the XiaoZhi HTTPS service")
    if len(raw) > 65536:
        fail("OTA response too large")
    if status not in (200, 202):
        fail("unexpected HTTP status " + str(status))
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        fail("invalid JSON returned by XiaoZhi")
    if not isinstance(data, dict):
        fail("invalid OTA response object")
    return status, data


def write_credentials(ident, data):
    if FIRST.exists() or SECOND.exists() or FIRST.is_symlink() or SECOND.is_symlink():
        fail("existing XiaoZhi credentials left untouched")
    ws = data.get("websocket")
    if not isinstance(ws, dict):
        fail("server did not return WebSocket settings")
    url, token = ws.get("url"), ws.get("token")
    if not isinstance(url, str) or not isinstance(token, str) or not token:
        fail("missing WebSocket URL or token")
    p = urllib.parse.urlsplit(url)
    if (p.scheme != "wss" or not p.hostname or p.username or p.password
            or any(c.isspace() for c in url) or len(url) > 2048
            or len(token) > 6144):
        fail("invalid WebSocket settings; refused")
    write_new(FIRST, {"mac": ident["mac"], "uuid": ident["uuid"]})
    try:
        write_new(SECOND, {"websocket": {"url": url, "token": token}})
    except Exception:
        FIRST.unlink()
        raise
    print("XIAOZHI_CONFIG_CREATED; files private (mode 600); run Duo1 --prepare")


def start(endpoint):
    ident = identity()
    if FIRST.exists() or SECOND.exists():
        fail("XiaoZhi configuration already exists; do not overwrite")
    status, data = post_json(endpoint, ident, ota_body(ident))
    if status != 200:
        fail("OTA configuration not ready (HTTP 202)")
    activation = data.get("activation")
    if isinstance(activation, dict):
        code = str(activation.get("code", ""))
        if not re.fullmatch(r"\d{6}", code):
            fail("activation code not provided; review XiaoZhi service docs")
        print("BIND_CODE=" + code)
        print("Enter this code in your own xiaozhi.me Console > Agent > Add Device.")
        print("Then run --finish. No tokens have been printed or saved.")
        return
    write_credentials(ident, data)


def finish(endpoint):
    ident = identity()
    if FIRST.exists() or SECOND.exists():
        fail("credentials already exist; do not overwrite")
    status, _ = post_json(endpoint + "activate", ident, {})
    if status == 202:
        print("BIND_PENDING; check the code in your XiaoZhi Console, then retry --finish")
        return
    status, data = post_json(endpoint, ident, ota_body(ident))
    if status != 200 or isinstance(data.get("activation"), dict):
        fail("activation not confirmed by fresh OTA response")
    write_credentials(ident, data)


def main(argv=None):
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ota-url", default=DEFAULT_OTA, help="trusted XiaoZhi HTTPS OTA endpoint")
    cmd = ap.add_mutually_exclusive_group(required=True)
    cmd.add_argument("--init", action="store_true", help="create persistent device identity")
    cmd.add_argument("--start", action="store_true", help="ask service for six-digit binding code")
    cmd.add_argument("--finish", action="store_true", help="confirm activation and save credentials")
    a = ap.parse_args(argv)
    endpoint = ota_endpoint(a.ota_url)
    if a.init:
        init()
    elif a.start:
        start(endpoint)
    else:
        finish(endpoint)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        # Errors are deliberately generic; never include private responses or tokens.
        sys.exit("STOP: " + str(exc))
