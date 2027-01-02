"""磁盘上的样子。dl/ 由网页服务直接发，off/ 是关着的渠道，tmp/ 是没传完的。

以数据库为准，这里随时能照着它重新摆一遍，所以中途断了，下一轮会补好。"""

import fcntl
import hashlib
import os
import shutil
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

from .manifest import PLAIN, SHA256, SIGNED, SUMS, Bad, Later, name_ok, path_ok, sums
from .text import T

SPARE = 1 << 30  # 磁盘至少给别人留这么多
STALE = 86400  # 没传完的放多久，秒


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class Shelf:
    def __init__(self, root: Path) -> None:
        self.root, self.tmp = root, root / "tmp"
        self._seen: dict[Path, tuple[tuple[int, int, int], str]] = {}  # 算过的 SHA-256，文件没动就不重算
        for name in ("dl", "off", "tmp"):
            self._folder(root / name)

    @staticmethod
    def _folder(path: Path) -> None:
        path.mkdir(exist_ok=True)
        path.chmod(0o755)  # 网页服务用别的账号读，不能跟着进程的 umask 走

    @contextmanager
    def locked(self) -> Iterator[None]:
        """动公开的文件之前先占住，几个线程、几个进程都算。"""
        with (self.tmp / "lock").open("w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            yield

    def home(self, project: str, name: str, open: bool = True) -> Path:
        return self.root / ("dl" if open else "off") / name_ok(project) / name_ok(name)

    def move(self, project: str, name: str, open: bool) -> Path:
        """开着的放进 dl/，关着的放进 off/。"""
        here, there = self.home(project, name, open), self.home(project, name, not open)
        if there.is_dir() and not here.is_dir():
            self._folder(here.parent)
            there.rename(here)
        elif there.is_dir():  # 两边都有，是上次只搬了一半
            shutil.rmtree(there)
        self._folder(here.parent)
        self._folder(here)
        return here

    def remove(self, project: str, name: str) -> None:
        for open in (True, False):
            here = self.home(project, name, open)
            if here.is_dir():
                shutil.rmtree(here)
            if here.parent.is_dir() and not any(here.parent.iterdir()):
                here.parent.rmdir()

    # ---------------- 还没传完的 ----------------

    def part(self, channel: int, sha256: str, kind: str) -> Path:
        """每个渠道各放各的，别的渠道的凭据碰不到。kind：get 是拉来的，put 是推来的和手动传的。"""
        if not SHA256.fullmatch(sha256):
            raise Bad(T("sum.bad"))
        return self.tmp / f"{channel}-{sha256}.{kind}"

    def tidy(self, channel: int, keep: set[str]) -> None:
        """传到一半又不要了的，马上删，不占地方。"""
        for path in self.tmp.glob(f"{channel}-*.put"):
            if path.name.removeprefix(f"{channel}-").removesuffix(".put") not in keep:
                path.unlink(missing_ok=True)

    def finish(self, part: Path, size: int, sha256: str) -> None:
        """收完了，核对。不对就扔掉，下次从头来。"""
        if not part.is_file() or part.stat().st_size != size or digest(part) != sha256:
            part.unlink(missing_ok=True)
            raise Bad(T("file.differs"))

    def room(self, size: int, limit: int) -> None:
        """放得下才开始。limit 是这个插件一共能占多少。"""
        if shutil.disk_usage(self.root).free - size < SPARE:
            raise Later(T("disk.full"))
        if self.used() + size > limit:
            raise Later(T("space.full"))

    def left(self, limit: int) -> int:
        """还能放多少，上限和磁盘哪个先到算哪个。"""
        return min(limit - self.used(), shutil.disk_usage(self.root).free - SPARE)

    def used(self) -> int:
        total = 0
        for path in self.root.rglob("*"):
            try:
                total += path.stat().st_size if path.is_file() else 0
            except FileNotFoundError:
                continue
        return total

    def sweep(self) -> None:
        for path in self.tmp.iterdir():
            if path.name != "lock" and path.stat().st_mtime < time.time() - STALE:
                path.unlink(missing_ok=True)

    # ---------------- 对外的 ----------------

    def has(self, home: Path, file: dict) -> bool:
        """有这个文件，内容也对。"""
        path = home / path_ok(file["name"])
        try:
            at = path.stat()
            if not path.is_file() or at.st_size != file["size"]:
                return False
            which = at.st_ino, at.st_mtime_ns, at.st_size
            if (known := self._seen.get(path)) is None or known[0] != which:
                known = self._seen[path] = which, digest(path)
        except (FileNotFoundError, NotADirectoryError):
            return False
        return known[1] == file["sha256"]

    def place(self, home: Path, file: dict, part: Path) -> None:
        """核对过的放到对外的文件夹。清单还没换，这时没人知道它。"""
        path = home / path_ok(file["name"])
        if path.parent != home:
            self._folder(path.parent)
        part.chmod(0o644)
        part.replace(path)

    def write(self, home: Path, name: str, data: bytes) -> None:
        path = home / path_ok(name)
        if path.is_file() and path.read_bytes() == data:
            return
        if path.parent != home:
            self._folder(path.parent)
        part = self.tmp / "small"
        part.write_bytes(data)
        part.chmod(0o644)
        os.replace(part, path)

    def show(self, home: Path, manifest: bytes, signed: bytes | None, files: list[dict]) -> None:
        """换清单。签过名的那份最后换，软件认的是它。"""
        if signed:
            self.write(home, SUMS, sums(files))
        self.write(home, PLAIN, manifest)
        if signed:
            self.write(home, SIGNED, signed)

    def prune(self, home: Path, keep: Iterable[str]) -> None:
        """只留这几个文件，清单另算。"""
        keep = {*keep, SUMS, PLAIN, SIGNED}
        for path in home.rglob("*"):
            if path.is_file() and path.relative_to(home).as_posix() not in keep:
                path.unlink()
