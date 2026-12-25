"""本机上的假 GitHub，和一把签名用的钥匙。examples/try.py 也用它。"""

import base64
import functools
import hashlib
import http.server
import json
import re
import threading
import time
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from eavekit_downloads.hub import Hub
from eavekit_downloads.manifest import SIGNED


class Pages(http.server.SimpleHTTPRequestHandler):
    """带断点续传。app.cut 是先断一次：发了这么多字节就断开。"""

    protocol_version = "HTTP/1.0"

    def log_message(self, *_):
        pass

    def do_GET(self):
        app = self.server.app
        app.asked.append(self.path)
        if self.path in app.turn:
            self.send_response(302)
            self.send_header("Location", app.turn[self.path])
            self.end_headers()
            return
        path = Path(self.translate_path(self.path))
        if not path.is_file():
            self.send_error(404)
            return
        data, start = path.read_bytes(), 0
        if m := re.match(r"bytes=(\d+)-", self.headers.get("Range", "")):
            start = int(m[1])
            app.ranges.append(start)
        self.send_response(206 if start else 200)
        self.send_header("Content-Length", str(len(data) - start))
        self.end_headers()
        body = data[start:]
        if app.cut and len(body) > app.cut:
            body, app.cut = body[:app.cut], 0
        while body and app.wait:  # 慢吞吞地给
            self.wfile.write(body[:1000])
            body = body[1000:]
            time.sleep(app.wait)
        self.wfile.write(body)


class FakeHub(Hub):
    def __init__(self, folder: Path) -> None:
        super().__init__()
        self.folder, self.asked, self.ranges, self.turn, self.cut, self.wait = folder, [], [], {}, 0, 0
        folder.mkdir(parents=True, exist_ok=True)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Pages, directory=folder))
        self.server.app = self
        self.here = f"http://127.0.0.1:{self.server.server_port}"
        self.site, self.raw = f"{self.here}/site", f"{self.here}/raw"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def _ok(self, url, mirrors):
        return url.startswith(self.here) or super()._ok(url, mirrors)

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Key:
    def __init__(self) -> None:
        self._key = ec.generate_private_key(ec.SECP256R1())
        spki = self._key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        self.public = base64.b64encode(spki).decode()
        self.pem = self._key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()

    def sign(self, plain: bytes) -> bytes:
        r, s = decode_dss_signature(self._key.sign(plain, ec.ECDSA(hashes.SHA256())))
        raw = r.to_bytes(32) + s.to_bytes(32)
        return json.dumps({"schema": 1, "payload": base64.b64encode(plain).decode(), "signature": base64.b64encode(raw).decode()}).encode()


def make(key: Key, version: str, channel: str = "release", files: dict[str, bytes] | None = None, **more) -> tuple[bytes, dict[str, bytes]]:
    """一版：签过名的清单和安装包。"""
    files = {f"app-{version}.apk": version.encode() * 1000, f"app-{version}.exe": b"exe" + version.encode() * 500} if files is None else files
    told = {name: {"name": name, "size": len(body), "sha256": hashlib.sha256(body).hexdigest()} for name, body in files.items()}
    return key.sign(json.dumps({"schema": 2, "channel": channel, "version": version, "files": told, **more}).encode()), files


def upload(folder: Path, signed: bytes, files: dict[str, bytes]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / SIGNED).write_bytes(signed)
    for name, body in files.items():
        (folder / name).write_bytes(body)
