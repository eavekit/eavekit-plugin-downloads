import hashlib
from datetime import UTC, datetime

import pytest
from eavekit import testing
from hub import FakeHub, Key, make, upload

from eavekit_downloads import Downloads


class Vault:
    def tag(self, use, text):
        return hashlib.sha256(f"secret {use} {text}".encode()).hexdigest()


class World:
    """站点、假 GitHub 和钥匙。"""

    def __init__(self, lab, hub, key):
        self.lab, self.hub, self.key, self.site = lab, hub, key, lab.site
        self.web = lab.client("downloads:read downloads:manage")
        self.plugin = lab.kit.plugins[0]
        self.root = lab.site.folder / "data/downloads"

    def add(self, **more):
        body = {"project": "app", "name": "release", "repo": "me/app", "follow": "latest", "keys": [self.key.public]} | more
        return self.web.post("/downloads/channels", json=body)

    def release(self, version, where="site/me/app/releases/latest/download", **more):
        signed, files = make(self.key, version, **more)
        upload(self.hub.folder / where, signed, files)
        return signed, files

    def token(self, *names, project="app"):
        got = self.web.post("/downloads/tokens", json={"project": project, "names": names or ["release"]})
        return self.lab.client(authorization=f"Bearer {got.json()['token']}")

    def push(self, door, signed, files, channel="release", size=700):
        """推一版，返回最后一步的回答。"""
        got = door.post("/downloads/push", json={"channel": channel, "signed": signed.decode()})
        if got.status_code != 200 or not got.json()["id"]:
            return got
        for f in got.json()["files"]:
            body = files[f["name"]]
            for at in range(f["have"], len(body), size):
                door.post("/downloads/push/part", params={"id": got.json()["id"], "sha256": f["sha256"], "at": at}, content=body[at:at + size])
        return door.post(f"/downloads/push/{got.json()['id']}/done")

    def work(self):
        with self.site.session() as db:
            self.plugin.work(db)

    def look(self, project="app", name="release"):
        return next(c for c in self.web.get("/downloads").json()["channels"] if (c["project"], c["name"]) == (project, name))

    def now(self, **which):
        c = self.look(**which)
        return next((v["version"] for v in c["versions"] if v["id"] == c["current"]), None)

    def names(self, where="dl/app/release"):
        home = self.root / where
        return sorted(p.relative_to(home).as_posix() for p in home.rglob("*") if p.is_file())

    def checks(self):
        with self.site.session() as db:
            return self.plugin.checks(db)


@pytest.fixture
def world(tmp_path, monkeypatch):
    hub, key = FakeHub(tmp_path / "hub"), Key()
    site = testing.Site(tmp_path, ("storage", "step_up", "people"))
    site.clock = datetime(2026, 12, 25, 12, tzinfo=UTC)
    site.grants = {1: {"downloads:manage"}}
    site.stored = {"downloads_url": "https://www.example.com/dl", "downloads_space": 2048, "downloads_mirrors": [], "downloads_log": ""}
    with testing.lab(tmp_path, Downloads(hub), provide={"vault": Vault()}, site=site) as lab:
        monkeypatch.setattr(lab.kit, "wake", lambda name: None)  # 测试里自己叫，不另开线程
        made = World(lab, hub, key)
        made.web.post("/downloads/keep", json={"versions": 2})  # 多数测试要看清理
        yield made
    hub.close()
