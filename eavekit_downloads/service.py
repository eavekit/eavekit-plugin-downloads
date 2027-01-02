"""推送、拉取、手动传，和换版。数据库里记着该是什么样，磁盘照着它摆。

先后不能换：动数据库和公开的文件之前先占 shelf.locked()；连外面之前先把数据库连接还掉。"""

import hashlib
import json
import logging
import secrets
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from eavekit import Refuse, i18n
from sqlalchemy import delete, func, insert, select, update

from . import manifest, reader
from .hub import REPO, Hub
from .lines import Lines
from .manifest import Bad, Later, Release, newer, open_plain, open_signed, path_ok, print_of
from .shelf import Shelf
from .store import channel, count, keep, mark, token, version
from .text import T, again, told, why

log = logging.getLogger("eavekit.downloads")
PIECE = 2 << 20  # 一段最多多大
BATCH = 4 << 20  # 日志一次读多少
WAITING = 3  # 一个渠道最多留几份没传完的
QUIET = 24 * 3600 * 1000  # 拉不下来，多久以后才告诉站长


class Stopped(Exception):
    """服务在关闭，下到一半先放着。"""


def same(a: list[dict], b: list[dict]) -> bool:
    key = lambda files: sorted((f["name"], f["size"], f["sha256"]) for f in files)
    return key(a) == key(b)


class Downloads:
    def __init__(self, kit: Any, hub: Hub) -> None:
        self.kit, self.host, self.hub = kit, kit.host, hub
        self.now: dict[int, tuple[int, int]] = {}  # 正在取的渠道：下了多少，一共多少
        self.stopping = False
        self.lines = Lines(self, hub)
        self.unread = ""  # 访问日志读不到的原因
        self._shelf: Shelf | None = None

    @property
    def shelf(self) -> Shelf:
        if self._shelf is None:
            self._shelf = Shelf(self.host.data_dir("downloads"))
        return self._shelf

    def time(self) -> int:
        return int(self.host.now().timestamp() * 1000)

    def limit(self) -> int:
        return int(self.host.setting("downloads_space")) << 20

    # ---------------- 来源 ----------------

    def seal(self, project: str, name: str, follow: str, repo: str, place: str, keys: list[str]) -> str:
        """印记。站点的密钥不在数据库里，只改得到数据库的人盖不出来。站点没有 vault 就是空的。"""
        vault = self.kit.service("vault")
        return vault.tag("downloads", json.dumps([project, name, follow, repo, place, keys])) if vault else ""

    def _sealed(self, row: Any) -> None:
        if row.seal != self.seal(row.project, row.name, row.follow, row.repo, row.place, row.keys):
            raise Bad(T("seal"))

    def save(self, db: Any, project: str, name: str, follow: str, repo: str, place: str, keys: list[str]) -> bool:
        """加一个渠道，有了就换来源和公钥。返回是不是新加的。不提交，调用的一方占着 locked()。"""
        repo, place = "" if follow == "none" else repo, place if follow == "branch" else ""
        if follow != "none" and (not REPO.fullmatch(repo) or repo.endswith((".", ".git"))):
            raise Refuse(T("repo.bad"))
        if follow != "none" and not keys:
            raise Refuse(T("pull.signed"))
        try:
            if follow == "branch":
                path_ok(place)
            keys = [manifest.clean_key(k) for k in keys]
        except (Bad, ValueError) as e:
            raise Refuse(why(e)) from None
        new = {"follow": follow, "repo": repo, "place": place, "keys": keys, "seal": self.seal(project, name, follow, repo, place, keys),
               "checked": None, "problem": "", "said": None, "urgent": False, "since": None}
        old = db.execute(select(channel).where(channel.c.project == project, channel.c.name == name)).one_or_none()
        if old is None:
            db.execute(insert(channel).values(project=project, name=name, open=True, skip="", **new))
            return True
        now = self._version(db, old.current)
        if now and bool(now.signed) != bool(keys):
            raise Refuse(T("sign.swap"), 409)
        if now and keys:
            try:
                open_signed(now.signed, name, keys)
            except Bad:
                raise Refuse(T("sign.old"), 409) from None
        db.execute(update(channel).where(channel.c.id == old.id).values(**new))
        return False

    def _channel(self, db: Any, id: int) -> Any:
        row = db.execute(select(channel).where(channel.c.id == id)).one_or_none()
        if row is None:
            raise Refuse(T("channel.none"), 404)
        return row

    def _version(self, db: Any, id: int | None) -> Any:
        return db.execute(select(version).where(version.c.id == id)).one_or_none() if id else None

    # ---------------- 自动取 ----------------

    def work(self, db: Any) -> None:
        """每个渠道看一遍。一个不成不影响别的。"""
        self.shelf.sweep()
        with self.shelf.locked():
            self.lines.show(db)
        db.rollback()
        old = db.scalars(select(version.c.id).where(version.c.ready.is_(False), version.c.at < self.time() - 86400_000)).all()
        if old:
            db.execute(delete(version).where(version.c.id.in_(old)))
            db.commit()
        for id in db.scalars(select(channel.c.id).order_by(channel.c.id)).all():
            row = db.execute(select(channel).where(channel.c.id == id)).one_or_none()
            if row is None:
                continue
            state = {"problem": "", "said": None, "urgent": False, "since": None}
            try:
                self._sealed(row)
                self._settle(db, id)
                if row.open:
                    self._whole(db, row)
                    if row.follow != "none":
                        self._follow(db, row)
            except Stopped:
                db.rollback()
                return
            except (Bad, Later, OSError) as e:
                db.rollback()
                text = why(e) if isinstance(e, Bad | Later) else T("disk.write", why=type(e).__name__)
                state = {"problem": text[:300], "said": told(text), "urgent": not isinstance(e, Later), "since": row.since or self.time()}  # 从第一次不成的时候算起
                log.warning("%s 的 %s 没有换：%s", row.project, row.name, text)
            finally:
                self.now.pop(id, None)
            # 期间换过来源的，这次看到的不算数
            db.execute(update(channel).where(channel.c.id == id, channel.c.seal == row.seal, channel.c.repo == row.repo).values(checked=self.time(), **state))
            db.commit()

    def _whole(self, db: Any, row: Any) -> None:
        now, home = self._version(db, row.current), self.shelf.home(row.project, row.name)
        if row.follow == "none" and now and (lost := [f["name"] for f in now.files if not self.shelf.has(home, f)]):
            raise Bad(T("lost.push", name=lost[0]))

    def _settle(self, db: Any, id: int) -> None:
        """照数据库把磁盘摆好。上次停在半路的，这里补上。"""
        self.host.release(db)
        with self.shelf.locked():
            row = db.execute(select(channel).where(channel.c.id == id)).one_or_none()
            if row and self._extra(db, row)[1]:  # 上次改少了，没清完
                self._commit(db, id)
            elif row:
                self._show(db, row)
        db.rollback()

    def _show(self, db: Any, row: Any) -> None:
        home = self.shelf.move(row.project, row.name, row.open)
        if now := self._version(db, row.current):
            got = self._told(row, now)
            self.shelf.show(home, got.manifest, got.signed, got.files)

    def _told(self, row: Any, v: Any) -> Release:
        """库里存着的一版。有签名的再验一次，只信签过名的那份，别的列可能被人改过。"""
        return open_signed(v.signed or b"", row.name, row.keys) if row.keys else open_plain(v.manifest, v.files)

    def _new(self, db: Any, row: Any, got: Release) -> bool:
        """要不要换成它。只往新的换；同一版只许补说明和丢了的文件。"""
        now = self._version(db, row.current)
        if now and got.version == now.version:
            if not same(got.files, now.files):
                raise Bad(T("same.version", version=got.version))
            home = self.shelf.home(row.project, row.name, row.open)
            return (got.manifest, got.signed) != (now.manifest, now.signed) or not all(self.shelf.has(home, f) for f in got.files)
        return newer(got.version, now.version if now else "") and newer(got.version, row.skip)

    def _follow(self, db: Any, row: Any) -> None:
        """先走镜像，最后直接连 GitHub。有一条路拿到新的就停；都说没有新的，只要有一条通就算好。"""
        mirrors = [m.rstrip("/") + "/" for m in self.host.setting("downloads_mirrors") if m]
        fine, worst = False, None
        for way in [*mirrors, ""]:
            base = way + self.hub.base(row.repo, row.follow, row.place)
            self.host.release(db)
            try:
                got = open_signed(self.hub.small(base + manifest.SIGNED, mirrors), row.name, row.keys)
                if self._new(db, row, got):
                    self.host.release(db)
                    self._get(row, base, mirrors, got)
                    self._publish(db, row, got, "pull")
                    return
                fine = True
            except (Bad, Later) as e:
                # 镜像给错的不算出事，它本来就不可信；GitHub 自己给的不对才要紧
                worst = Later(T("mirror.bad", why=why(e))) if way and isinstance(e, Bad) else worst if isinstance(worst, Bad) else e
        if worst and (isinstance(worst, Bad) or not fine):
            raise worst

    def _get(self, row: Any, base: str, mirrors: list[str], got: Release) -> None:
        home = self.shelf.home(row.project, row.name)
        lost, done = [f for f in got.files if not self.shelf.has(home, f)], 0
        total = sum(f["size"] for f in lost)
        self.shelf.room(total, self.limit())

        def go_on(have: int) -> None:
            self.now[row.id] = done + have, total
            if self.stopping:
                raise Stopped

        for f in lost:
            part = self.shelf.part(row.id, f["sha256"], "get")
            fresh = not part.exists()
            self.hub.large(base + f["name"], mirrors, part, f["size"], go_on)
            try:
                self.shelf.finish(part, f["size"], f["sha256"])
            except Bad:
                if fresh:
                    raise
                raise Later(T("resume")) from None
            done += f["size"]

    def _place(self, row: Any, home: Path, got: Release, kind: str) -> None:
        """把这一版的文件放到对外的文件夹。每个都重新算过 SHA-256，全对了才动。"""
        lost = [(f, self.shelf.part(row.id, f["sha256"], kind)) for f in got.files if not self.shelf.has(home, f)]
        for f, part in lost:
            if not part.is_file() or part.stat().st_size < f["size"]:  # 没传完的留着，还能接着传
                raise Bad(T("lost", name=f["name"]))
            self.shelf.finish(part, f["size"], f["sha256"])
        for f, part in lost:
            self.shelf.place(home, f, part)

    def _publish(self, db: Any, seen: Any, got: Release, by: str, waiting: int = 0) -> bool:
        """换成这一版，返回换了没有。waiting 是推送时等着的那一条，换上以后编号不变，回信丢了还能再问。"""
        self.host.release(db)
        with self.shelf.locked():
            row = db.execute(select(channel).where(channel.c.id == seen.id)).one_or_none()
            # 下的这段时间里，站长可能关了、换了来源，或者手动换了版
            which = lambda c: (c.current, c.skip, c.seal, c.repo, c.place, c.keys)
            if row is None or not row.open or which(row) != which(seen):
                return False
            self._no_clash(db, row.id, got)
            home = self.shelf.move(row.project, row.name, True)
            self._place(row, home, got, "put" if by == "push" else "get")
            now = self._version(db, row.current)
            if now and now.version == got.version:  # 只是说明改了，或者补回丢了的文件
                db.execute(update(version).where(version.c.id == now.id).values(manifest=got.manifest, signed=got.signed))
            else:
                db.execute(delete(version).where(version.c.channel == row.id, version.c.version == got.version))
                keep = {"id": waiting} if waiting else {}
                id = db.execute(insert(version).values(**keep, channel=row.id, version=got.version, manifest=got.manifest, signed=got.signed, files=got.files,
                                                       ready=True, by=by, at=self.time())).inserted_primary_key[0]
                db.execute(update(channel).where(channel.c.id == row.id).values(current=id, skip=""))
                log.info("%s 的 %s 换成 %s", row.project, row.name, got.version)
            db.execute(update(channel).where(channel.c.id == row.id).values(problem="", said=None, urgent=False, since=None))
            self._commit(db, row.id)
            return True

    def _no_clash(self, db: Any, id: int, got: Release) -> None:
        """留着的别的版本里，不能有同名却不一样的文件：一个地址只能是一份内容。"""
        kept = db.scalars(select(version.c.files).where(version.c.channel == id, version.c.ready, version.c.version != got.version))
        have = {f["name"]: f["sha256"] for files in kept for f in files}
        for f in got.files:
            if have.get(f["name"], f["sha256"]) != f["sha256"]:
                raise Bad(T("clash", name=f["name"]))

    def _extra(self, db: Any, row: Any) -> tuple[list, list]:
        """全部版本，和其中该清掉的。没定过留几版就都留着，对外的那一版什么时候都不清。"""
        kept = db.execute(select(version).where(version.c.channel == row.id, version.c.ready).order_by(version.c.at.desc(), version.c.id.desc())).all()
        others = [v for v in kept if v.id != row.current]
        fixed = self.kept(db)
        most = fixed.get(row.project, fixed.get("", 0))
        return kept, others[max(most, 2) - 1:] if most else []

    def _commit(self, db: Any, id: int) -> None:
        """记下来，再换对外的清单，最后清掉多出来的旧版。要占着 locked()。"""
        row = db.execute(select(channel).where(channel.c.id == id)).one()
        kept, gone = self._extra(db, row)
        if gone:
            db.execute(delete(version).where(version.c.id.in_([v.id for v in gone])))
        db.commit()
        self._show(db, row)
        self.shelf.prune(self.shelf.home(row.project, row.name, row.open), [f["name"] for v in kept if v not in gone for f in v.files])
        db.rollback()

    # ---------------- 留几版 ----------------

    def kept(self, db: Any) -> dict[str, int]:
        """留几版：空的键是总的，别的是单独定过的项目。0 是全部留着。"""
        return {"": 0} | {k.project: k.versions for k in db.execute(select(keep))}

    def set_keep(self, db: Any, project: str, versions: int | None, seen: list[int]) -> None:
        """定留几版，马上清掉多出来的。versions 空着是照总的。

        seen 是站长在页面上看到会删的那几版。要删的比看到的多，就一版都不删，设置也不改。要占着 locked()，自己提交。"""
        if project and not db.execute(select(channel.c.id).where(channel.c.project == project)).first():
            raise Refuse(T("app.none"), 404)
        db.execute(delete(keep).where(keep.c.project == project))
        if versions is not None:
            db.execute(insert(keep).values(project=project, versions=versions))
        rows = db.execute(select(channel).order_by(channel.c.id)).all()
        gone = {c.id: [v.id for v in self._extra(db, c)[1]] for c in rows}
        if not {v for some in gone.values() for v in some} <= {*seen}:
            db.rollback()
            raise Refuse(T("keep.changed"), 409)
        db.commit()
        for c in rows:
            if gone[c.id]:
                try:  # 一个渠道不对，不影响别的。没清完的，自动取的那一轮会接着清，也会告诉站长哪里不对
                    self._sealed(c)
                    self._commit(db, c.id)
                except (Bad, OSError) as e:
                    db.rollback()
                    log.warning("%s 的 %s 没清完：%s", c.project, c.name, e)

    def drop(self, db: Any, id: int) -> tuple[str, str, str]:
        """删掉留着的一版，没传完的也行。返回项目、渠道、版本。自己提交。"""
        with self.shelf.locked():
            want = self._version(db, id)
            if want is None:
                raise Refuse(T("version.none"), 404)
            row = self._channel(db, want.channel)
            if row.current == id:
                raise Refuse(T("version.current"), 409)
            try:
                self._sealed(row)
                db.execute(delete(version).where(version.c.id == id))
                self._commit(db, row.id)
            except Bad as e:
                raise Refuse(why(e), 409) from None
            self._tidy(db, row.id)
        return row.project, row.name, want.version

    # ---------------- 手动 ----------------

    def switch(self, db: Any, id: int, open: bool) -> None:
        with self.shelf.locked():
            row = self._channel(db, id)
            db.execute(update(channel).where(channel.c.id == id).values(open=open))
            db.commit()
            self.shelf.move(row.project, row.name, open)

    def remove(self, db: Any, id: int) -> None:
        """先删文件再删记录：中途断了，剩下的是一条没有文件的记录，不会有没人管的公开文件。"""
        with self.shelf.locked():
            row = self._channel(db, id)
            self.shelf.remove(row.project, row.name)
            db.execute(delete(version).where(version.c.channel == id))
            for t in db.execute(select(token).where(token.c.project == row.project)).all():  # 名字留着，以后重新加同名的，旧凭据就又能用了
                if names := [n for n in t.names if n != row.name]:
                    db.execute(update(token).where(token.c.id == t.id).values(names=names))
                else:
                    db.execute(delete(token).where(token.c.id == t.id))
            db.execute(delete(channel).where(channel.c.id == id))
            if not db.execute(select(channel.c.id).where(channel.c.project == row.project)).first():
                db.execute(delete(keep).where(keep.c.project == row.project))
            db.commit()

    def verify(self, row: Any, signed: bytes) -> Release:
        if not row.keys:
            raise Refuse(T("push.only"), 409)
        self._sealed(row)
        return open_signed(signed, row.name, row.keys)

    def offer(self, db: Any, id: int, signed: bytes) -> dict:
        """要手动换的一版：先交清单，验过了才收文件。不提交。"""
        row = self._channel(db, id)
        try:
            got = self.verify(row, signed)
            if db.execute(select(version.c.id).where(version.c.channel == id, version.c.version == got.version, version.c.ready)).first():
                raise Refuse(T("version.have", version=got.version), 409)
            return self._wait(db, row, got, "hand")
        except (Bad, Later) as e:
            raise Refuse(why(e)) from None

    def _wait(self, db: Any, row: Any, got: Release, by: str) -> dict:
        """记下来等文件，返回还差哪些。同一版重新交一次，收过的接着算。"""
        self._no_clash(db, row.id, got)
        home = self.shelf.home(row.project, row.name, row.open)
        self.shelf.room(sum(f["size"] - self._have(row.id, home, f) for f in got.files), self.limit())
        db.execute(delete(version).where(version.c.channel == row.id, version.c.version == got.version, version.c.ready.is_(False)))
        old = db.scalars(select(version.c.id).where(version.c.channel == row.id, version.c.ready.is_(False)).order_by(version.c.id.desc())).all()
        db.execute(delete(version).where(version.c.id.in_(old[WAITING - 1:])))
        id = db.execute(insert(version).values(channel=row.id, version=got.version, manifest=got.manifest, signed=got.signed, files=got.files,
                                               ready=False, by=by, at=self.time())).inserted_primary_key[0]
        self._tidy(db, row.id)
        return {"id": id, "version": got.version, "files": [f | {"have": self._have(row.id, home, f)} for f in got.files]}

    def _tidy(self, db: Any, id: int) -> None:
        waiting = db.scalars(select(version.c.files).where(version.c.channel == id, version.c.ready.is_(False)))
        self.shelf.tidy(id, {f["sha256"] for files in waiting for f in files})

    def _have(self, id: int, home: Path, file: dict) -> int:
        part = self.shelf.part(id, file["sha256"], "put")
        have = part.stat().st_size if part.is_file() else 0
        return file["size"] if self.shelf.has(home, file) else have if have <= file["size"] else 0

    def _wanted(self, db: Any, id: int, sha256: str) -> tuple[Any, dict]:
        """只收交过清单、还没换上的那一版里的文件。"""
        row = self._version(db, id)
        file = next((f for f in row.files if f["sha256"] == sha256), None) if row and not row.ready else None
        if file is None:
            raise Refuse(T("file.none"), 404)
        return row, file

    def put(self, db: Any, id: int, sha256: str, at: int, data: bytes) -> int:
        """收一段，返回这个文件一共收了多少。id 是交清单时给的。"""
        row, file = self._wanted(db, id, sha256)
        size, part = file["size"], self.shelf.part(row.channel, sha256, "put")
        self.host.release(db)
        with self.shelf.locked():
            have = part.stat().st_size if part.is_file() else 0
            if have > size:  # 另一版说的大小不一样，那时传的不算
                part.unlink()
                have = 0
            if not data or at != have or have + len(data) > size:
                raise Refuse(T("order"), 409)
            try:
                self.shelf.room(len(data), self.limit())
            except Later as e:
                raise Refuse(why(e), 507) from None
            with part.open("ab") as out:
                out.write(data)
            have += len(data)
            if have == size:
                try:
                    self.shelf.finish(part, size, sha256)
                except Bad as e:
                    raise Refuse(why(e)) from None
        return have

    def use(self, db: Any, id: int) -> tuple[str, str, str]:
        """对外换成这一版，旧的新的都行。返回项目、渠道、版本。"""
        with self.shelf.locked():
            want = self._version(db, id)
            if want is None:
                raise Refuse(T("version.none"), 404)
            row = self._channel(db, want.channel)
            if not row.open:
                raise Refuse(T("channel.off"), 409)
            home, now = self.shelf.move(row.project, row.name, True), self._version(db, row.current)
            try:
                self._sealed(row)
                got = self._told(row, want)
                self._no_clash(db, row.id, got)
                self._place(row, home, got, "put")
            except Bad as e:
                raise Refuse(why(e), 409) from None
            # 退回去的，自动取包不能又换回来：记下最新见过的，等比它新的
            seen = row.skip
            if now and newer(now.version, seen):
                seen = now.version
            db.execute(update(version).where(version.c.id == id).values(ready=True, files=got.files))
            db.execute(update(channel).where(channel.c.id == row.id).values(current=id, skip=seen if seen and newer(seen, want.version) else ""))
            self._commit(db, row.id)
            return row.project, row.name, want.version

    def forget(self, db: Any, id: int) -> None:
        """退回时记下的那个版本不算了，以后比现在新的就换。误推了一个很大的版本号，退回以后用它。"""
        self._channel(db, id)
        db.execute(update(channel).where(channel.c.id == id).values(skip=""))

    # ---------------- 推送 ----------------

    def give(self, db: Any, project: str, names: list[str]) -> str:
        """发一把凭据，只在这时看得到全文。"""
        have = db.scalars(select(channel.c.name).where(channel.c.project == project, channel.c.name.in_(names))).all()
        if not names or {*have} != {*names}:
            raise Refuse(T("channel.none"), 404)
        text = "dl_" + secrets.token_urlsafe(32)
        db.execute(insert(token).values(project=project, names=sorted({*names}), hash=self._hash(text), tail=text[-4:], at=self.time()))
        return text

    def take_back(self, db: Any, id: int) -> str:
        row = db.execute(select(token).where(token.c.id == id)).one_or_none()
        if row is None:
            raise Refuse(T("token.none"), 404)
        db.execute(delete(token).where(token.c.id == id))
        for c in self._allowed(db, row).values():  # 它传到一半的也不要了，不占别人的地方
            db.execute(delete(version).where(version.c.channel == c.id, version.c.ready.is_(False), version.c.by == "push"))
            self._tidy(db, c.id)
        return row.project

    @staticmethod
    def _hash(text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()  # 凭据有 256 位随机，不用慢哈希

    def who(self, db: Any, header: str) -> Any:
        """认凭据，顺便记下用过。"""
        kind, _, text = header.partition(" ")
        row = db.execute(select(token).where(token.c.hash == self._hash(text))).one_or_none() if kind.lower() == "bearer" and text else None
        if row is None:
            raise Refuse(T("token.bad"), 401)
        return row

    def _allowed(self, db: Any, who: Any) -> dict[str, Any]:
        rows = db.execute(select(channel).where(channel.c.project == who.project)).all()
        return {c.name: c for c in rows if c.name in who.names}

    def push(self, db: Any, who: Any, name: str, signed: bytes, plain: bytes, files: list[dict]) -> dict:
        """推送的一版：先交清单，返回要传哪些。已经有了、比现在旧的，不用传。不提交。"""
        row = self._allowed(db, who).get(name)
        if row is None:
            raise Refuse(T("token.deny"), 403)
        if not row.open:
            raise Refuse(T("channel.closed"), 409)
        db.execute(update(token).where(token.c.id == who.id).values(used=self.time()))
        try:
            if row.keys:
                got = self.verify(row, signed)
            else:
                self._sealed(row)
                got = open_plain(plain, files)
            if not self._new(db, row, got):
                return {"id": 0, "version": got.version, "now": self._version(db, row.current).version if row.current else "", "skip": row.skip, "files": []}
            return self._wait(db, row, got, "push")
        except Later as e:
            raise Refuse(why(e), 507) from None
        except Bad as e:
            raise Refuse(why(e), 409) from None

    def _mine(self, db: Any, who: Any, id: int) -> tuple[Any, Any]:
        """这把凭据推的那一版，和它的渠道。"""
        want = self._version(db, id)
        row = next((c for c in self._allowed(db, who).values() if want and c.id == want.channel), None)
        if row is None or want.by != "push":
            raise Refuse(T("version.again"), 404)
        return row, want

    def push_part(self, db: Any, who: Any, id: int, sha256: str, at: int, data: bytes) -> int:
        self._mine(db, who, id)
        return self.put(db, id, sha256, at, data)

    def push_have(self, db: Any, who: Any, id: int, sha256: str) -> int:
        row, _ = self._mine(db, who, id)
        _, file = self._wanted(db, id, sha256)
        return self._have(row.id, self.shelf.home(row.project, row.name, row.open), file)

    def push_done(self, db: Any, who: Any, id: int) -> str:
        """文件都到了，公开。这期间站长换过版、关了渠道的，不换。自己提交。"""
        row, want = self._mine(db, who, id)
        if want.ready and row.current == want.id:  # 上次的回信丢了，又问一遍
            return want.version
        if want.ready:
            raise Refuse(T("use.changed"), 409)
        try:
            self._sealed(row)
            got = self._told(row, want)
            if not self._new(db, row, got) or not self._publish(db, row, got, "push", id):
                raise Refuse(T("use.changed"), 409)
        except Bad as e:
            raise Refuse(why(e), 409) from None
        db.execute(delete(version).where(version.c.id == id, version.c.ready.is_(False)))
        db.commit()
        return got.version

    # ---------------- 数下载 ----------------

    def prefix(self) -> str:
        return (urlsplit(self.host.setting("downloads_url")).path.rstrip("/") or "/dl") + "/"

    def tally(self, db: Any) -> None:
        self.unread = ""
        if not (path := self.host.setting("downloads_log")):
            return
        try:
            for _ in range(10):
                more = self._read(db, Path(path))
                db.commit()
                if not more:
                    break
        except OSError as e:
            db.rollback()
            self.unread = T("log.bad", why=type(e).__name__)
        db.execute(delete(count).where(count.c.day < (self.host.now().date() - timedelta(days=730)).isoformat()))
        db.commit()

    def _read(self, db: Any, path: Path) -> bool:
        """接着上次读一批，返回还有没有。读到哪和数出来的一起提交，中途断了也不会数两遍。"""
        was, now = db.execute(select(mark).where(mark.c.path == str(path))).one_or_none(), reader.name(path)
        source, place, moved = path, 0, False
        if was and was.file == now:
            place = was.place if was.place <= path.stat().st_size else 0  # 变短了是被清空过，从头读
        elif was and (old := reader.older(path, was.file)):
            source, place, moved = old, was.place, True  # 换了新日志，旧的先读完
        lines, end = reader.read(source, place, BATCH)
        if moved and end == place:  # 旧的读完了，下一批从新的开头读
            file, end, more = now, 0, True
        else:
            file, more = reader.name(source), moved or end - place >= BATCH // 2
        sizes = {(c.project, c.name, f["name"]): f["size"] for c in db.execute(select(channel.c.id, channel.c.project, channel.c.name))
                 for files in db.scalars(select(version.c.files).where(version.c.channel == c.id)) for f in files}
        sent, refused = reader.tally(lines, self.prefix(), sizes, self.host.now().tzinfo)
        for key in {*sent, *refused}:
            day, project, name, file_name = key
            mine = (count.c.day == day, count.c.project == project, count.c.name == name, count.c.file == file_name)
            if not db.execute(update(count).where(*mine).values(bytes=count.c.bytes + sent[key], refused=count.c.refused + refused[key])).rowcount:
                db.execute(insert(count).values(day=day, project=project, name=name, file=file_name, size=sizes[key[1:]], bytes=sent[key], refused=refused[key]))
        db.execute(delete(mark).where(mark.c.path == str(path)))
        db.execute(insert(mark).values(path=str(path), file=file, place=end))
        return more

    # ---------------- 给人看 ----------------

    def checks(self, db: Any) -> dict[str, str]:
        out = ({"downloads log": self.unread} if self.unread else {}) | self.lines.bad(db)
        biggest = max((sum(f["size"] for f in files) for files in db.scalars(select(version.c.files).where(version.c.ready))), default=0)
        if (left := self.shelf.left(self.limit())) < max(self.limit() // 10, biggest):
            out["downloads space"] = T("space", mb=max(left, 0) >> 20)
        for c in db.execute(select(channel).where(channel.c.problem != "", channel.c.open)):
            if c.urgent or c.since and c.since < self.time() - QUIET:
                out[f"downloads {c.project}/{c.name}"] = T("failed", what=T("what", project=c.project, name=c.name), why=again(c.problem, c.said))
        return out

    def look(self, db: Any) -> dict:
        month = (self.host.now().date() - timedelta(days=29)).isoformat()
        file = (count.c.project, count.c.name, count.c.file)
        rows = select(*file, func.max(count.c.size), func.sum(count.c.bytes), func.sum(count.c.refused)).group_by(*file)
        total = {(p, n, f): float(sent) / size for p, n, f, size, sent, _ in db.execute(rows)}
        recent: dict[tuple[str, str], list[float]] = {}
        for p, n, _, size, sent, refused in db.execute(rows.where(count.c.day >= month)):
            here = recent.setdefault((p, n), [0, 0])
            here[0] += float(sent) / size
            here[1] += int(refused)
        versions: dict[int, list] = {}
        for v in db.execute(select(version).order_by(version.c.at.desc(), version.c.id.desc())):
            versions.setdefault(v.channel, []).append(v)
        out = []
        for c in db.execute(select(channel).order_by(channel.c.project, channel.c.id)):
            times, refused = recent.get((c.project, c.name), (0, 0))
            out.append({
                "id": c.id, "project": c.project, "name": c.name, "repo": c.repo, "follow": c.follow, "place": c.place, "prints": [print_of(k) for k in c.keys],
                "open": c.open, "current": c.current, "skip": c.skip, "checked": c.checked, "problem": again(c.problem, c.said), "since": c.since,
                "getting": self.now.get(c.id), "times": round(times), "refused": refused,
                "versions": [{
                    "id": v.id, "version": v.version, "at": v.at, "by": v.by, "ready": v.ready, "size": sum(f["size"] for f in v.files),
                    "files": [{"name": f["name"], "size": f["size"], "times": round(total.get((c.project, c.name, f["name"]), 0))} for f in v.files],
                } for v in versions.get(c.id, [])],
            })
        tokens = [{"id": t.id, "project": t.project, "names": t.names, "tail": t.tail, "at": t.at, "used": t.used} for t in db.execute(select(token).order_by(token.c.id))]
        return i18n.local({"url": self.host.setting("downloads_url").rstrip("/"), "counting": bool(self.host.setting("downloads_log")),
                "used": self.shelf.used(), "limit": self.limit(), "left": max(self.shelf.left(self.limit()), 0),
                "keep": self.kept(db), "channels": out, "tokens": tokens, "lines": self.lines.look(db)})

