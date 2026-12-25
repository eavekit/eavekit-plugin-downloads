"""从 GitHub 或镜像拉取，推送之外的备用。

经过谁都一样：清单要验签名，安装包要核对校验值。只去 GitHub 和站长填的镜像，跳转也一样，填错来源也连不到站点内部。"""

import http.client
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote, urlsplit

from .manifest import SMALL, Bad, Later

REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}")
SLOW = 20 << 10  # 每秒不到这么多字节就换一条路，已经下的留着接着下


class _Stay(urllib.request.HTTPRedirectHandler):
    def __init__(self, ok: Callable[[str], bool]) -> None:
        self.ok = ok

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self.ok(newurl):
            raise Later("被转到了别的网站")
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
            raise Later("镜像地址要以 https:// 开头")
        # 安装包不能被压缩，不然大小对不上
        request = urllib.request.Request(url, headers={"User-Agent": "eavekit-downloads", "Accept-Encoding": "identity", **({"Range": f"bytes={start}-"} if start else {})})
        try:
            return urllib.request.build_opener(_Stay(ok)).open(request, timeout=30)
        except urllib.error.HTTPError as e:
            e.close()
            raise Later("没有这个文件" if e.code == 404 else f"对方回了 {e.code}") from None
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise Later(f"连不上：{type(e).__name__}") from None

    def small(self, url: str, mirrors: list[str]) -> bytes:
        try:
            with self._ask(url, mirrors) as res:
                data = res.read(SMALL + 1)
        except (OSError, http.client.HTTPException) as e:
            raise Later(f"下到一半断了：{type(e).__name__}") from None
        if len(data) > SMALL:
            raise Bad("清单太大了")
        return data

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
                            raise Later("太慢了")
        except (OSError, http.client.HTTPException) as e:
            raise Later(f"下到一半断了：{type(e).__name__}") from None
        if have < size:
            raise Later("下到一半断了")

    def base(self, repo: str, follow: str, place: str) -> str:
        """这个渠道的文件都在哪个地址下面。"""
        return f"{self.site}/{repo}/releases/latest/download/" if follow == "latest" else f"{self.raw}/{repo}/{quote(place)}/"
