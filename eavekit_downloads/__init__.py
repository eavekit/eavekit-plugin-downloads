"""软件下载。清单和签名在 manifest.py，拉取在 hub.py，磁盘在 shelf.py，表在 store.py，怎么换版在 service.py。"""

import base64
import binascii
from typing import Literal

from eavekit import Permission, Plugin, Refuse, Setting, Task, public
from fastapi import APIRouter, Body, Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from . import service, store
from .hub import Hub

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
    version = "0.1.0"
    project = "eavekit/eavekit-plugin-downloads"
    needs = ("storage", "step_up")
    uses = ("vault",)
    provides = ("downloads.publish",)
    metadata = store.meta
    permissions = (
        Permission("downloads:read", "看对外的是哪一版、下了多少次", "软件下载"),
        Permission("downloads:manage", "加项目、换版、开关渠道", "软件下载"),
    )
    settings = (
        Setting("downloads_url", "下载目录的网址", "", "例如 https://www.example.com/dl，页面上的链接用它"),
        Setting("downloads_keep", "每个渠道留几版", 2, "多出来的旧版自动删", unit="版", least=2, most=10),
        Setting("downloads_space", "一共最多占多少", 2048, "到了就不再取新的", unit="MB", least=100, most=102400),
        Setting("downloads_mirrors", "拉取用的镜像", "", "几个用逗号隔开，写在 GitHub 地址前面的那种，例如 https://mirror.example/ 。空着就只连 GitHub", many=True, careful=True),
        Setting("downloads_log", "访问日志", "", "网站的访问日志，nginx 的 combined 写法。空着就不数下载次数"),
    )
    tasks = (Task("看有没有新的安装包", "work", 30), Task("数下载次数", "tally", 10))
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

    def checks(self, db):
        return self.downloads.checks(db)

    def tell(self, db, title):
        host = self.kit.host
        if "people" in host.capabilities:
            host.notify(db, host.who_can(db, "downloads:manage"), "downloads.source", title, "不是你改的，马上去后台看看", host.page("/downloads"))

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
            what = f"{body.project} 的 {body.name}"
            host.step_up(db, request, me, f"改 {what} 的来源")
            with it.shelf.locked():
                new = it.save(db, body.project, body.name, body.follow, body.repo, body.place, body.keys)
                host.audit(db, me, "downloads.source", f"{body.project}/{body.name}", body.repo)
                self.tell(db, f"软件下载{'多了' if new else '改了'} {what} 的来源")
                db.commit()
            self.kit.wake("看有没有新的安装包")
            return it.look(db)

        @api.post("/fetch")
        def fetch(me=manage()):
            """马上看一次有没有新的，不等半小时"""
            self.kit.wake("看有没有新的安装包")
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
            host.step_up(db, request, me, "删掉一个下载渠道")
            it.remove(db, id)
            host.audit(db, me, "downloads.remove", str(id))
            db.commit()
            return it.look(db)

        @api.post("/channels/{id}/offer")
        def offer(id: int, body: Offer, request: Request, me=manage(), db=host.db()):
            """手动换一版：先交 version.signed.json，返回要传哪些文件"""
            host.step_up(db, request, me, "手动换安装包")
            got = it.offer(db, id, body.signed.encode("utf-8", "replace"))
            db.commit()
            return got

        @api.post("/parts")
        def put(body: Piece, me=manage(), db=host.db()):
            """传一段文件，返回收了多少"""
            try:
                data = base64.b64decode(body.data, validate=True)
            except binascii.Error:
                raise Refuse("这一段不完整") from None
            return {"have": it.put(db, body.id, body.sha256, body.at, data)}

        @api.post("/versions/{id}/use")
        def use(id: int, request: Request, me=manage(), db=host.db()):
            """对外换成这一版，也用来退回上一版"""
            host.step_up(db, request, me, "换对外的安装包")
            project, name, version = it.use(db, id)
            host.audit(db, me, "downloads.use", f"{project}/{name}", version)
            db.commit()
            return it.look(db)

        @api.post("/tokens")
        def give(body: Give, request: Request, me=manage(), db=host.db()):
            """发一把推送用的凭据，全文只在这次返回"""
            host.step_up(db, request, me, "发推送凭据")
            text = it.give(db, body.project, body.names)
            host.audit(db, me, "downloads.give", body.project, "、".join(body.names))
            self.tell(db, f"软件下载给 {body.project} 发了一把推送凭据")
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
                raise Refuse("一段最多 2 MB", 413)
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
