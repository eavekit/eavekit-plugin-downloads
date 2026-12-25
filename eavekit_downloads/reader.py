"""从网站的访问日志里数下载。只看发出去多少字节，不记是谁下的。不碰数据库。"""

import re
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from urllib.parse import unquote

# nginx 自带的 combined 写法，后面多几栏也行：地址 - 用户 [时间] "请求" 状态 字节数
LINE = re.compile(r'\S+ \S+ \S+ \[([^\]]+)\] "GET (\S+)[^"]*" (200|206|429) (\d+)')
MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def when(text: str) -> datetime:
    """25/Dec/2026:13:05:30 +0800。不用 strptime，它跟着系统语言认月份，也慢。"""
    day, month, rest = text.split("/")
    year, hour, minute, second = rest[:13].split(":")[0], *rest[5:13].split(":")
    sign, zone = -1 if rest[14] == "-" else 1, rest[15:19]
    return datetime(int(year), MONTHS[month], int(day), int(hour), int(minute), int(second), tzinfo=UTC) - sign * timedelta(hours=int(zone[:2]), minutes=int(zone[2:]))


def tally(lines: Iterable[str], prefix: str, sizes: dict[tuple[str, str, str], int], zone: tzinfo | None) -> tuple[Counter, Counter]:
    """数一批日志，返回发出的字节和回了 429 的次数，都按 (日期, 项目, 渠道, 文件)。sizes 里没有的文件不数，别人乱点撑不大数据库。"""
    sent, refused = Counter(), Counter()
    for line in lines:
        if not (m := LINE.match(line)):
            continue
        at, target, status, size = m.groups()
        path = unquote(target.split("?")[0], errors="replace")
        if not path.startswith(prefix):
            continue
        which = tuple(path[len(prefix):].split("/", 2))
        if which not in sizes:
            continue
        try:
            day = when(at).astimezone(zone).date().isoformat()
        except (ValueError, KeyError, IndexError):
            continue
        if status == "429":
            refused[day, *which] += 1
        else:
            sent[day, *which] += int(size)
    return sent, refused


def name(path: Path) -> str:
    """认出是不是同一个文件。换日志时旧的会改名，编号不变。"""
    s = path.stat()
    return f"{s.st_dev}-{s.st_ino}"


def older(path: Path, file: str) -> Path | None:
    """上次读的那个文件改名以后在哪，压缩过的就不找了。"""
    for p in path.parent.glob(f"{path.name}*"):
        if p != path and p.suffix != ".gz" and p.is_file() and name(p) == file:
            return p
    return None


def read(path: Path, place: int, most: int) -> tuple[list[str], int]:
    """从 place 往后读最多 most 字节，只要整行。返回这些行和新的位置。"""
    with path.open("rb") as f:
        f.seek(place)
        part = f.read(most)
    end = part.rfind(b"\n") + 1
    if not end and len(part) == most:  # 一行比整批还长，跳过去，不然永远停在这里
        end = most
    return part[:end].decode("utf-8", "replace").splitlines(), place + end
