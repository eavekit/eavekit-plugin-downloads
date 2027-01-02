"""软件下载。清单和签名在 manifest.py，拉取在 hub.py，磁盘在 shelf.py，表在 store.py，怎么换版在 service.py。"""

import base64
import binascii
import secrets
from typing import Annotated, Literal

from eavekit import Permission, Plugin, Refuse, Setting, Task, i18n, public
from fastapi import APIRouter, Body, Header, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import service, store
from .hub import Hub
from .text import T

SLUG = r"^[a-z0-9][a-z0-9-]{0,39}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(Strict):
    project: str = Field(pattern=SLUG)
    name: str = Field(pattern=SLUG)
    follow: Literal["none", "latest", "branch"] = "none"
    repo: str = Field("", max_length=140)
    place: str = Field("", max_length=200)
    keys: list[str] = Field([], max_length=3)


class Switch(Strict):
    open: bool


class Keep(Strict):
    """project 空着是总的。versions 是每个渠道留几版：0 是全部留着，空着是照总的，只有单个项目能空着。"""

    project: str = Field("", pattern=r"^([a-z0-9][a-z0-9-]{0,39})?$")
    versions: int | None = Field(ge=0, le=100)
    gone: list[int] = Field([], max_length=10000)

    @model_validator(mode="after")
    def fits(self):
        if self.versions == 1 or self.versions is None and not self.project:
            raise ValueError(i18n.local(T("keep.least")))
        return self


class Offer(Strict):
    signed: str = Field(max_length=3 << 20)


class Piece(Strict):
    id: int
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    at: int = Field(ge=0)
    data: str = Field(max_length=service.PIECE * 4 // 3 + 4)


class Give(Strict):
    project: str = Field(pattern=SLUG)
    names: list[str] = Field(min_length=1, max_length=20)


class File(Strict):
    name: str = Field(max_length=200)
    size: int
    sha256: str = Field(max_length=64)


class Push(Strict):
    """有签名的交 signed，也就是 version.signed.json 的原文；没有的交 plain（version.json 的原文）和 files。"""

    channel: str = Field(max_length=40)
    signed: str = Field("", max_length=3 << 20)
    plain: str = Field("", max_length=64 << 10)
    files: list[File] = Field([], max_length=40)


CODE = Field(pattern=r"^[a-z0-9][a-z0-9.-]{0,79}$")  # 固定的代号，软件拿它记住选了哪条


class Kind(Strict):
    base: str = Field("", max_length=220)
    sample: str = Field("", max_length=400)
    sha256: str = Field("", pattern=r"^([0-9a-f]{64})?$")


class Mirror(Strict):
    id: str = CODE
    name: str = Field(min_length=1, max_length=40)
    open: bool = True
    urls: dict[str, str] = Field(max_length=6)


class Origin(Strict):
    id: str = CODE
    name: str = Field(min_length=1, max_length=40)
    open: bool = True
    kinds: dict[Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,19}$")], Kind] = Field(min_length=1, max_length=6)
    mirrors: list[Mirror] = Field([], max_length=20)


class Lines(Strict):
    """version 是改之前看到的那一版。先后就是清单里的先后。"""

    version: int
    sources: list[Origin] = Field(max_length=30)


class Try(Strict):
    """mirror 是镜像的地址，空的是直连。key 写了就把结果记下来。"""

    base: str = Field(max_length=220)
    sample: str = Field(max_length=400)
    sha256: str = Field("", pattern=r"^([0-9a-f]{64})?$")
    mirror: str = Field("", max_length=220)
    key: str = Field("", max_length=200)


class Publish:
    """留给别的插件的接口，例如网盘：交清单，再一段段交文件。真正换上还要站长自己点，这里换不了。"""

    def __init__(self, downloads: service.Downloads) -> None:
        self._downloads = downloads

    def offer(self, db, channel: int, signed: bytes) -> dict:
        return self._downloads.offer(db, channel, signed)

    def put(self, db, id: int, sha256: str, at: int, data: bytes) -> int:
        return self._downloads.put(db, id, sha256, at, data)


class Downloads(Plugin):
    name = "downloads"
    title = "软件下载"
    tags = ("网站", "文件")
    protocol = "0.1"
    version = "0.4.3"
    project = "eavekit/eavekit-plugin-downloads"
    needs = ("storage", "step_up")
    uses = ("vault",)
    provides = ("downloads.publish",)
    metadata = store.meta
    permissions = (
        Permission("downloads:read", T("perm.read"), T("plugin.title")),
        Permission("downloads:manage", T("perm.manage"), T("plugin.title")),
    )
    settings = (
        Setting("downloads_url", T("set.url"), "", T("set.url.help")),
        Setting("downloads_space", T("set.space"), 2048, T("set.space.help"), unit="MB", least=100, most=102400),
        Setting("downloads_mirrors", T("set.mirrors"), "", T("set.mirrors.help"), many=True, careful=True),
        Setting("downloads_log", T("set.log"), "", T("set.log.help")),
    )
    tasks = (
        Task("检查安装包更新", "work", 30, title=T("task.work")),
        Task("统计下载次数", "tally", 10, title=T("task.tally")),
        Task("测试下载线路", "check", 360, title=T("task.check")),
    )
    slots = {"monitor.checks": "checks"}
    large_bodies = (("POST", "/downloads/parts"), ("POST", "/downloads/push/part"))

    def __init__(self, hub: Hub | None = None) -> None:
        self.hub = hub or Hub()

    def setup(self, kit):
        self.kit, self.downloads = kit, service.Downloads(kit, self.hub)
        kit.provide("downloads.publish", Publish(self.downloads))

    def start(self):
        self.downloads.stopping = False

    def stop(self):
        self.downloads.stopping = True

    def work(self, db):
        self.downloads.work(db)

    def tally(self, db):
        self.downloads.tally(db)

    def check(self, db):
        self.downloads.lines.check(db)

    def checks(self, db):
        return self.downloads.checks(db)

    def tell(self, db, title):
        host = self.kit.host
        if "people" in host.capabilities:
            host.notify(db, host.who_can(db, "downloads:manage"), "downloads.source", title, T("tell.check"), host.page("/downloads"))

    def routers(self):
        host, it, api = self.kit.host, self.downloads, APIRouter(prefix="/downloads")
        manage = lambda: host.user("downloads:manage")

        @api.get("")
        def look(me=host.user("downloads:read"), db=host.db()):
            """每个项目、每个渠道对外的是哪一版，占多少，下了多少次"""
            return it.look(db)

        @api.post("/channels")
        def save(body: Source, request: Request, me=manage(), db=host.db()):
            """加一个渠道，已经有的就换来源和公钥"""
            what = T("what", project=body.project, name=body.name)
            host.step_up(db, request, me, T("step.source", what=what))
            with it.shelf.locked():
                new = it.save(db, body.project, body.name, body.follow, body.repo, body.place, body.keys)
                host.audit(db, me, "downloads.source", f"{body.project}/{body.name}", body.repo)
                self.tell(db, T("tell.added", what=what) if new else T("tell.changed", what=what))
                db.commit()
            self.kit.wake("检查安装包更新")  # i18n: 定时任务名
            return it.look(db)

        @api.post("/lines")
        def lines(body: Lines, request: Request, me=manage(), db=host.db()):
            """换线路清单，马上对外生效"""
            host.step_up(db, request, me, T("step.lines"))
            with it.shelf.locked():
                it.lines.save(db, body.version, [s.model_dump() for s in body.sources])
                host.audit(db, me, "downloads.lines")
                db.commit()
                it.lines.show(db)
            return it.look(db)

        @api.post("/lines/test")
        def test(body: Try, me=manage(), db=host.db()):
            """从服务器试一条线路：多久回话、多快、内容对不对。还没存的也能试"""
            got = it.lines.test(db, body.base, body.sample, body.sha256, body.mirror)
            if body.key:
                it.lines.note(db, {body.key: got})
            return i18n.local(got)

        @api.get("/lines/here", response_class=HTMLResponse)
        def here(me=manage(), db=host.db()):
            """在浏览器里打开的一页，从自己的网络测全部线路。关在沙盒里，碰不到后台"""
            nonce = secrets.token_urlsafe(16)
            rules = (f"sandbox allow-scripts; default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; connect-src https:; "
                     "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
            return HTMLResponse(it.lines.here(db, nonce), headers={"Content-Security-Policy": rules, "Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})

        @api.post("/keep")
        def keep(body: Keep, request: Request, me=manage(), db=host.db()):
            """定旧版本留几版，马上清掉多出来的。gone 是页面上列出来要删的，实际要删的比它多就不改"""
            if body.gone:
                host.step_up(db, request, me, T("step.drop"))
            with it.shelf.locked():
                host.audit(db, me, "downloads.keep", body.project, "" if body.versions is None else str(body.versions))
                it.set_keep(db, body.project, body.versions, body.gone)
            return it.look(db)

        @api.post("/versions/{id}/remove")
        def drop(id: int, request: Request, me=manage(), db=host.db()):
            """删掉留着的一版，对外的那一版删不了"""
            host.step_up(db, request, me, T("step.drop"))
            project, name, version = it.drop(db, id)
            host.audit(db, me, "downloads.drop", f"{project}/{name}", version)
            db.commit()
            return it.look(db)

        @api.post("/fetch")
        def fetch(me=manage()):
            """马上看一次有没有新的，不等半小时"""
            self.kit.wake("检查安装包更新")  # i18n: 定时任务名
            return {"ok": True}

        @api.post("/channels/{id}/switch")
        def switch(id: int, body: Switch, me=manage(), db=host.db()):
            """对外开着还是关着。关着时文件还在，只是谁也下不到"""
            it.switch(db, id, body.open)
            host.audit(db, me, "downloads.open" if body.open else "downloads.close", str(id))
            db.commit()
            return it.look(db)

        @api.post("/channels/{id}/forget")
        def forget(id: int, me=manage(), db=host.db()):
            """不再跳过退回时的那个版本，以后比现在新的就换"""
            it.forget(db, id)
            host.audit(db, me, "downloads.forget", str(id))
            db.commit()
            return it.look(db)

        @api.post("/channels/{id}/remove")
        def remove(id: int, request: Request, me=manage(), db=host.db()):
            """删掉一个渠道和它的安装包"""
            host.step_up(db, request, me, T("step.remove"))
            it.remove(db, id)
            host.audit(db, me, "downloads.remove", str(id))
            db.commit()
            return it.look(db)

        @api.post("/channels/{id}/offer")
        def offer(id: int, body: Offer, request: Request, me=manage(), db=host.db()):
            """手动换一版：先交 version.signed.json，返回要传哪些文件"""
            host.step_up(db, request, me, T("step.offer"))
            got = it.offer(db, id, body.signed.encode("utf-8", "replace"))
            db.commit()
            return got

        @api.post("/parts")
        def put(body: Piece, me=manage(), db=host.db()):
            """传一段文件，返回收了多少"""
            try:
                data = base64.b64decode(body.data, validate=True)
            except binascii.Error:
                raise Refuse(T("piece.bad")) from None
            return {"have": it.put(db, body.id, body.sha256, body.at, data)}

        @api.post("/versions/{id}/use")
        def use(id: int, request: Request, me=manage(), db=host.db()):
            """对外换成这一版，也用来退回上一版"""
            host.step_up(db, request, me, T("step.use"))
            project, name, version = it.use(db, id)
            host.audit(db, me, "downloads.use", f"{project}/{name}", version)
            db.commit()
            return it.look(db)

        @api.post("/tokens")
        def give(body: Give, request: Request, me=manage(), db=host.db()):
            """发一把推送用的凭据，全文只在这次返回"""
            host.step_up(db, request, me, T("step.token"))
            text = it.give(db, body.project, body.names)
            host.audit(db, me, "downloads.give", body.project, T("names", names=body.names))
            self.tell(db, T("tell.token", project=body.project))
            db.commit()
            return {"token": text}

        @api.post("/tokens/{id}/remove")
        def take_back(id: int, me=manage(), db=host.db()):
            """作废一把凭据，马上生效"""
            host.audit(db, me, "downloads.take_back", it.take_back(db, id))
            db.commit()
            return it.look(db)

        by_token = [public("项目发版时推安装包，凭 Authorization 里的凭据，在 service.who 里核对")]

        @api.post("/push", dependencies=by_token)
        def push(body: Push, authorization: str = Header(""), db=host.db()):
            """推一版：先交清单，返回要传哪些文件、每个已经收了多少。id 是 0 就不用传"""
            signed, plain = body.signed.encode("utf-8", "replace"), body.plain.encode("utf-8", "replace")
            got = it.push(db, it.who(db, authorization), body.channel, signed, plain, [f.model_dump() for f in body.files])
            db.commit()
            return got

        @api.post("/push/part", dependencies=by_token)
        def push_part(id: int, sha256: str = Query(pattern=r"^[0-9a-f]{64}$"), at: int = Query(ge=0), data: bytes = Body(media_type="application/octet-stream"),
                      authorization: str = Header(""), db=host.db()):
            """传一段，请求体就是文件里从 at 开始的字节，最多 2 MB"""
            who = it.who(db, authorization)
            if len(data) > service.PIECE:
                raise Refuse(T("piece.large"), 413)
            return {"have": it.push_part(db, who, id, sha256, at, data)}

        @api.post("/push/have", dependencies=by_token)
        def push_have(id: int, sha256: str = Query(pattern=r"^[0-9a-f]{64}$"), authorization: str = Header(""), db=host.db()):
            """断了以后问一声这个文件收了多少，从那里接着传"""
            return {"have": it.push_have(db, it.who(db, authorization), id, sha256)}

        @api.post("/push/{id}/done", dependencies=by_token)
        def push_done(id: int, authorization: str = Header(""), db=host.db()):
            """都传完了，公开这一版"""
            who = it.who(db, authorization)
            version = it.push_done(db, who, id)
            host.audit(db, None, "downloads.push", who.project, version)
            db.commit()
            return {"version": version}

        return [api]
