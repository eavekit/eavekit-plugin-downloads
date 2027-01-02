"""线路清单：每个来源的原地址是什么，有哪些镜像。放在下载目录最外面的 lines.json，各个软件更新时来读。

来源是文件原本在哪，镜像替它转一手。清单只说从哪下，内容对不对由软件自己核对，所以不签名。
站长没改过，就发插件自带的 sources.json 那份。"""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from html import escape
from importlib.resources import files
from typing import Any
from urllib.parse import urlsplit

from eavekit import Refuse, i18n
from sqlalchemy import insert, select, update

from .hub import HOST, Hub
from .store import line
from .text import T, again, told

FILE = "lines.json"
OURS = json.loads(files(__package__).joinpath("sources.json").read_text("utf-8"))
SITE = "site"  # 自己的网站，单独一个来源，没有镜像，原地址就是 downloads_url
# 软件怎么挑，几个软件都照这一份
PROBE = {"bytes": 262144, "timeout_ms": 5000, "ttl_hours": 24, "min_bytes_per_second": 20480, "slow_seconds": 15, "rest_minutes": 60}
BIG = 48 << 10  # 软件最多读 64 KB
PATIENCE = 3 * 24 * 3600 * 1000  # 连着多久不通才告诉站长
FRONT = re.compile(r"https://[A-Za-z0-9._~%/-]{1,200}/")


def plain(url: str) -> bool:
    """https://域名/一段/，不带账号、端口、参数，也不是 IP。"""
    return bool(FRONT.fullmatch(url)) and bool(HOST.fullmatch(urlsplit(url).netloc))


def mirror_ok(url: str) -> bool:
    front = url.removesuffix("{url}").removesuffix("{path}")
    return url in (front + "{url}", front + "{path}") and plain(front)


def way(base: str, mirror: str, original: str) -> str:
    """经过这个镜像该去哪拿。{url} 换成整个原地址，{path} 换成原地址去掉 base 剩下的那段。"""
    return mirror.replace("{url}", original).replace("{path}", original.removeprefix(base)) if mirror else original


class Lines:
    def __init__(self, it: Any, hub: Hub) -> None:
        self.it, self.hub = it, hub

    def _row(self, db: Any) -> Any:
        return db.execute(select(line)).one_or_none()

    def _now(self, db: Any) -> tuple[int, str, list[dict]]:
        """版本、什么时候改的、全部来源，停用的也在里面。"""
        if (row := self._row(db)) and row.sources is not None:
            return row.version, datetime.fromtimestamp(row.at / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), row.sources
        return OURS["version"], OURS["updated"], OURS["sources"]

    def _public(self, version: int, updated: str, sources: list[dict]) -> bytes:
        site, out = self.it.host.setting("downloads_url").rstrip("/"), []
        for s in sources:
            if not s["open"] or (s["id"] == SITE and not site):
                continue
            bases = {"file": f"{site}/"} if s["id"] == SITE else {k: v["base"] for k, v in s["kinds"].items()}
            out.append({"id": s["id"], "name": s["name"], "bases": bases, "mirrors": [{k: m[k] for k in ("id", "name", "urls")} for m in s["mirrors"] if m["open"]]})
        return (json.dumps({"schema": 1, "version": version, "updated": updated, "sources": out, "probe": PROBE}, ensure_ascii=False, indent=1) + "\n").encode()

    def show(self, db: Any) -> None:
        """照数据库写出去。要占着 locked()。"""
        self.it.shelf.write(self.it.shelf.root / "dl", FILE, self._public(*self._now(db)))

    def save(self, db: Any, seen: int, sources: list[dict]) -> None:
        """整份换掉。seen 是改之前看到的版本，别处先改过就不盖掉。不提交，要占着 locked()。"""
        version = self._now(db)[0]
        if seen != version:
            raise Refuse(T("lines.changed"), 409)
        once = lambda why, some: len({x["id"] for x in some}) == len(some) or self._no(why)
        if {"auto", "direct"} & {x["id"] for s in sources for x in (s, *s["mirrors"])}:
            raise Refuse(T("lines.reserved"))
        once(T("lines.twice"), sources)
        if SITE not in {s["id"] for s in sources}:
            raise Refuse(T("lines.site"))
        for s in sources:
            name = s["name"]
            once(T("lines.twice.in", name=name), s["mirrors"])
            if s["id"] == SITE:
                if s["mirrors"]:
                    raise Refuse(T("lines.site.mirror"))
                s["kinds"] = {"file": {"base": "", "sample": "", "sha256": ""}}
                continue
            for k in s["kinds"].values():
                if not plain(k["base"]):
                    raise Refuse(T("lines.base", name=name))
                if k["sample"] and not k["sample"].startswith(k["base"]):
                    raise Refuse(T("lines.sample", name=name))
            for m in s["mirrors"]:
                if not m["urls"] or not {*m["urls"]} <= {*s["kinds"]}:
                    raise Refuse(T("lines.one", name=m["name"]))
                if not all(map(mirror_ok, m["urls"].values())):
                    raise Refuse(T("lines.form", name=m["name"], a="{url}", b="{path}"))
        body = {"version": version + 1, "at": self.it.time(), "sources": sources}
        if len(self._public(version + 1, "", sources)) > BIG:
            raise Refuse(T("lines.long"))
        db.execute(update(line).values(**body) if self._row(db) else insert(line).values(id=1, checks={}, **body))

    @staticmethod
    def _no(why: str) -> None:
        raise Refuse(why)

    # ---------------- 试一试 ----------------

    def test(self, db: Any, base: str, sample: str, sha256: str, mirror: str) -> dict:
        """从服务器试一条，存没存过都行。只连外面的 https，内网的地址在 hub 里挡。"""
        if not plain(base) or not sample.startswith(base) or (mirror and not mirror_ok(mirror)):
            raise Refuse(T("lines.bad"))
        self.it.host.release(db)
        return self.hub.sample(way(base, mirror, sample), sha256) | {"at": self.it.time()}

    def note(self, db: Any, found: dict[str, dict]) -> None:
        """记下试的结果，键是 来源/镜像/类型，直连的镜像写空。"""
        with self.it.shelf.locked():
            row = self._row(db)
            was, keep = row.checks if row else {}, {key for key, *_ in self._all(self._now(db)[2])}
            new = {k: v for k, v in was.items() if k in keep}
            for key, got in found.items():
                if key in keep:
                    old = was.get(key, {})
                    new[key] = got | {"said": told(got["wrong"]), "since": (old.get("since") or got["at"]) if got["wrong"] else None,
                                      "good": old.get("good") if got["wrong"] else got["at"]}
            db.execute(update(line).values(checks=new) if row else insert(line).values(id=1, version=0, at=0, sources=None, checks=new))
            db.commit()

    @staticmethod
    def _all(sources: list[dict]) -> list[tuple[str, dict, dict | None, dict, str]]:
        out = []
        for s in sources:
            for kind, k in s["kinds"].items():
                if k["sample"]:
                    out.append((f"{s['id']}//{kind}", s, None, k, ""))
                    out += [(f"{s['id']}/{m['id']}/{kind}", s, m, k, m["urls"][kind]) for m in s["mirrors"] if kind in m["urls"]]
        return out

    def check(self, db: Any) -> None:
        """每条开着的镜像试一次。从服务器试，用户那边快不快由软件自己测。"""
        todo = [x for x in self._all(self._now(db)[2]) if x[2] and x[1]["open"] and x[2]["open"]]
        self.it.host.release(db)

        def one(x: tuple) -> tuple[str, dict] | None:
            key, _, _, k, mirror = x
            return None if self.it.stopping else (key, self.hub.sample(way(k["base"], mirror, k["sample"]), k["sha256"]) | {"at": self.it.time()})

        with ThreadPoolExecutor(4) as pool:
            self.note(db, dict(filter(None, pool.map(one, todo))))

    def here(self, db: Any, nonce: str) -> str:
        """给浏览器打开的一页，从站长自己的网络测。地址已经拼好，页面里不再拼。"""
        out: dict[str, list[dict]] = {}
        for key, s, m, k, mirror in self._all(self._now(db)[2]):
            if s["open"] and (m is None or m["open"]):
                title = i18n.local(T("lines.title", name=s["name"], kind=key.rpartition("/")[2])) if len(s["kinds"]) > 1 else s["name"]
                out.setdefault(title, []).append({"name": m["name"] if m else i18n.local(T("direct")), "url": way(k["base"], mirror, k["sample"]), "sha256": k["sha256"]})
        lines = json.dumps([{"title": t, "lines": some} for t, some in out.items()], ensure_ascii=False).replace("<", "\\u003c")
        # 页面里的字。{n} 留给页面自己填
        text = {"title": T("here.title"), "about": T("here.about"), "again": T("here.again"), "status": T("here.status", n="{n}"), "altered": T("net.altered"),
                "varies": T("here.varies"), "blind": T("here.blind"), "late": T("here.late", n="{n}"), "quiet": T("here.quiet", n="{n}"), "fail": T("here.fail"),
                "wait": T("here.wait"), "now": T("here.now"), "took": T("here.took", n="{n}"), "join": T("here.join", n="{n}"), "left": T("here.left", n="{n}"),
                "done": T("here.done")}
        text = {k: x.to(i18n.current()) for k, x in text.items()}
        page = files(__package__).joinpath("here.html").read_text("utf-8").replace("@LANG@", i18n.current())
        for k in ("title", "about", "again"):
            page = page.replace(f"@{k}@", escape(text[k]))
        return page.replace("@NONCE@", nonce).replace("@TEXT@", json.dumps(text, ensure_ascii=False)).replace("@LINES@", lines)

    def bad(self, db: Any) -> dict[str, str]:
        """以前通、后来连着几天不通的，给告警；内容不对的，没通过也告警。从服务器一直连不上的不算，用户那边可能是好的。"""
        row, early = self._row(db), self.it.time() - PATIENCE
        checks = row.checks if row else {}
        return {f"downloads line {key}": T("lines.down", source=s["name"], name=m["name"], why=again(c["wrong"], c.get("said")))
                for key, s, m, *_ in self._all(self._now(db)[2]) if m and m["open"] and s["open"] and (c := checks.get(key)) and c["since"] and c["since"] < early
                and (c.get("good") or c.get("altered", "内容" in c["wrong"]))}  # i18n: 0.4.1 以前存的没有 altered

    def look(self, db: Any) -> dict:
        (version, updated, sources), row = self._now(db), self._row(db)
        return {"version": version, "updated": updated, "sources": sources,
                "checks": {k: {x: y for x, y in c.items() if x != "said"} | {"wrong": again(c["wrong"], c.get("said"))} for k, c in (row.checks if row else {}).items()}}
