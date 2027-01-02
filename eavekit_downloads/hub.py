"""从 GitHub 或镜像拉取，推送之外的备用。

经过谁都一样：清单要验签名，安装包要核对校验值。只去 GitHub 和站长填的镜像，跳转也一样，填错来源也连不到站点内部。"""

import contextlib
import hashlib
import http.client
import ipaddress
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote, urlsplit

from .manifest import SMALL, Bad, Later
from .text import T

REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}")
HOST = re.compile(r"(?=.{4,100}$)([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]")  # 域名，不带端口，不是 IP
HEAD, TEST = 256 << 10, 8  # 试线路时下多大一段、最多等几秒
SLOW = 20 << 10  # 每秒不到这么多字节就换一条路，已经下的留着接着下


class Inside(OSError):
    """地址在内网，或者不是 https。"""


def outside(url: str) -> bool:
    at = urlsplit(url)
    return at.scheme == "https" and bool(HOST.fullmatch(at.netloc))


# 里面包着一个 IPv4 的几段 IPv6，看最后四个字节
WRAPPED = [ipaddress.ip_network(x) for x in ("64:ff9b::/96", "::/96", "::ffff:0:0:0/96")]


def far(text: str) -> bool:
    """是不是外面的 IP。"""
    ip = ipaddress.ip_address(text)
    if ip.version == 6 and any(ip in net for net in WRAPPED):
        ip = ipaddress.ip_address(ip.packed[-4:])
    return ip.is_global and not ip.is_multicast and not getattr(ip, "is_site_local", False)


def cut(sock: socket.socket, after: float) -> None:
    """到点就断开，不管对方是不是还在一个字节一个字节地回。"""
    same = sock.dup()

    def end() -> None:
        with same, contextlib.suppress(OSError):
            same.shutdown(socket.SHUT_RDWR)

    timer = threading.Timer(after, end)
    timer.daemon = True
    timer.start()


class _Line(http.client.HTTPSConnection):
    """先查出 IP，是外面的才连，连的就是查到的那个：中途换解析也绕不进内网。"""

    def connect(self) -> None:
        found = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        if not found or not all(far(x[4][0]) for x in found):
            raise Inside
        self.sock = socket.create_connection(found[0][4][:2], self.timeout)
        cut(self.sock, self.timeout)
        self.sock = self._context.wrap_socket(self.sock, server_hostname=self.host)


class _Outside(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_Line, req, context=ssl.create_default_context())


class _Stay(urllib.request.HTTPRedirectHandler):
    def __init__(self, ok: Callable[[str], bool], why: Exception | None = None) -> None:
        self.ok, self.why = ok, why or Later(T("net.away"))

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self.ok(newurl):
            raise self.why
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Hub:
    site, raw = "https://github.com", "https://raw.githubusercontent.com"
    patience = 60.0  # 过了这么久才嫌慢

    def _ok(self, url: str, mirrors: list[str]) -> bool:
        at = urlsplit(url)
        host = at.hostname or ""
        return at.scheme == "https" and (host == "github.com" or host.endswith(".githubusercontent.com") or host in {urlsplit(m).hostname for m in mirrors})

    def _ask(self, url: str, mirrors: list[str], start: int = 0):
        ok = lambda to: self._ok(to, mirrors)
        if not ok(url):
            raise Later(T("net.https"))
        # 安装包不能被压缩，不然大小对不上
        request = urllib.request.Request(url, headers={"User-Agent": "eavekit-downloads", "Accept-Encoding": "identity", **({"Range": f"bytes={start}-"} if start else {})})
        try:
            return urllib.request.build_opener(_Stay(ok)).open(request, timeout=30)
        except urllib.error.HTTPError as e:
            e.close()
            raise Later(T("net.none") if e.code == 404 else T("net.status", code=e.code)) from None
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise Later(T("net.fail", why=type(e).__name__)) from None

    def small(self, url: str, mirrors: list[str]) -> bytes:
        try:
            with self._ask(url, mirrors) as res:
                data = res.read(SMALL + 1)
        except (OSError, http.client.HTTPException) as e:
            raise Later(T("net.cut", why=type(e).__name__)) from None
        if len(data) > SMALL:
            raise Bad(T("list.large"))
        return data

    def sample(self, url: str, sha256: str) -> dict:
        """拿一个文件的开头试一条路：多久回话、多快、内容对不对。sha256 是空的就只看通不通。不抛错。

        wrong 只给人看，是不是内容不对看 altered。"""
        out, begin, body = {"ms": 0, "speed": 0, "sha256": "", "wrong": "", "altered": False}, time.monotonic(), b""
        request = urllib.request.Request(url, headers={"User-Agent": "eavekit-downloads", "Accept-Encoding": "identity", "Range": f"bytes=0-{HEAD - 1}"})
        try:
            if not outside(url):
                raise Inside
            with self.opener().open(request, timeout=TEST) as res:
                out["ms"] = round((time.monotonic() - begin) * 1000)
                while len(body) < HEAD and (block := res.read1(HEAD - len(body))):
                    body += block
                    if time.monotonic() - begin > TEST:
                        raise TimeoutError
                if time.monotonic() - begin > TEST:
                    raise TimeoutError
        except Inside:
            return out | {"wrong": T("net.public")}
        except urllib.error.HTTPError as e:
            e.close()
            return out | {"wrong": T("net.none") if e.code == 404 else T("net.status", code=e.code)}
        except (OSError, ValueError, http.client.HTTPException) as e:
            why = getattr(e, "reason", e)
            if isinstance(why, Inside):
                return out | {"wrong": T("net.public")}
            if isinstance(why, TimeoutError) or time.monotonic() - begin > TEST:  # 到点被断开的也算
                return out | {"wrong": T("net.part", s=TEST, kb=HEAD >> 10) if out["ms"] else T("net.quiet", s=TEST)}
            return out | {"wrong": T("net.fail", why=type(why).__name__)}
        out |= {"speed": round(len(body) / max(time.monotonic() - begin, 0.001)), "sha256": hashlib.sha256(body).hexdigest()}
        out["altered"] = not body or bool(sha256 and out["sha256"] != sha256)
        return out | {"wrong": T("net.altered") if out["altered"] else ""}

    def opener(self) -> urllib.request.OpenerDirector:
        """站长随手填的地址用它：不走代理，跳转也只跟外面的 https，解析到内网的不连。"""
        return urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay(outside, Inside()), _Outside())

    def large(self, url: str, mirrors: list[str], part: Path, size: int, go_on: Callable[[int], None]) -> None:
        """边下边写。上次断在哪就从哪接着下。go_on(下了多少) 抛错就停。"""
        have = part.stat().st_size if part.is_file() else 0
        if have > size:
            part.unlink()
            have = 0
        if have == size:
            return
        try:
            with self._ask(url, mirrors, have) as res:
                if have and res.status != 206:  # 不认断点的，从头来
                    have = 0
                first, begin = have, time.monotonic()
                with part.open("ab" if have else "wb") as out:
                    while have < size and (block := res.read1(min(1 << 18, size - have))):
                        out.write(block)
                        have += len(block)
                        go_on(have)
                        took = time.monotonic() - begin
                        if took > self.patience and have - first < took * SLOW:
                            raise Later(T("net.slow"))
        except (OSError, http.client.HTTPException) as e:
            raise Later(T("net.cut", why=type(e).__name__)) from None
        if have < size:
            raise Later(T("net.stop"))

    def base(self, repo: str, follow: str, place: str) -> str:
        """这个渠道的文件都在哪个地址下面。"""
        return f"{self.site}/{repo}/releases/latest/download/" if follow == "latest" else f"{self.raw}/{repo}/{quote(place)}/"
