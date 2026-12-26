"""旧版本留几版：没定过就全部留着，会删的先给站长看，看到的和要删的不一样就一版都不删。"""
import hashlib
import json

import pytest


@pytest.fixture
def shop(world):
    """两个项目，各推几版。"""
    world.web.post("/downloads/keep", json={"versions": 0})
    return Shop(world)


class Shop:
    def __init__(self, world):
        self.world, self.doors = world, {}

    def push(self, project, *versions, name="presets"):
        if (project, name) not in self.doors:
            self.world.add(project=project, name=name, follow="none", repo="", keys=[])
            self.doors[project, name] = self.world.token(name, project=project)
        door = self.doors[project, name]
        for v in versions:
            body = f"{project} {name} {v}".encode()
            file = {"name": f"p-{v}.json", "size": len(body), "sha256": hashlib.sha256(body).hexdigest()}
            id = door.post("/downloads/push", json={"channel": name, "plain": json.dumps({"version": v}), "files": [file]}).json()["id"]
            door.post("/downloads/push/part", params={"id": id, "sha256": file["sha256"], "at": 0}, content=body)
            assert door.post(f"/downloads/push/{id}/done").status_code == 200

    def channel(self, project, name="presets"):
        return self.world.look(project=project, name=name)

    def have(self, project, name="presets"):
        return [v["version"] for v in self.channel(project, name)["versions"]]

    def files(self, project):
        return [n for n in self.world.names(f"dl/{project}/presets") if n.startswith("p-")]

    def ids(self, project, *versions):
        return [v["id"] for v in self.channel(project)["versions"] if v["version"] in versions]

    def keep(self, versions, gone=(), **more):
        return self.world.web.post("/downloads/keep", json={"versions": versions, "gone": list(gone), **more})


def test_keeps_everything_until_told(shop):
    shop.push("a", *(f"1.{n}" for n in range(12)))
    shop.world.work()
    assert len(shop.have("a")) == 12 and shop.world.web.get("/downloads").json()["keep"] == {"": 0}
    # 退回到最旧的，再改成留 3 版：对外的那一版留着
    shop.world.web.post(f"/downloads/versions/{shop.ids('a', '1.0')[0]}/use")
    assert shop.keep(3, shop.ids("a", *(f"1.{n}" for n in range(1, 10)))).status_code == 200
    assert shop.have("a") == ["1.11", "1.10", "1.0"] and shop.channel("a")["current"] == shop.ids("a", "1.0")[0]
    assert shop.files("a") == ["p-1.0.json", "p-1.10.json", "p-1.11.json"]
    shop.push("a", "1.12")  # 以后来了新版，最旧的自动让位
    assert shop.have("a") == ["1.12", "1.11", "1.10"]


def test_one_project_on_its_own(shop):
    shop.push("a", "1.0", "1.1", "1.2", "1.3")
    shop.push("b", "1.0", "1.1", "1.2", "1.3")
    assert shop.keep(2, shop.ids("a", "1.0", "1.1"), project="a").status_code == 200
    assert shop.have("a") == ["1.3", "1.2"] and len(shop.have("b")) == 4
    shop.keep(0, project="b")
    assert shop.keep(3).status_code == 200  # 总的改了，单独定过的不动
    assert shop.world.web.get("/downloads").json()["keep"] == {"": 3, "a": 2, "b": 0}
    assert len(shop.have("b")) == 4
    assert shop.keep(None, project="b").status_code == 409 and len(shop.have("b")) == 4
    assert shop.keep(None, shop.ids("b", "1.0"), project="b").status_code == 200
    assert shop.have("b") == ["1.3", "1.2", "1.1"] and shop.world.web.get("/downloads").json()["keep"] == {"": 3, "a": 2}
    shop.world.web.post(f"/downloads/channels/{shop.channel('a')['id']}/remove")
    assert shop.world.web.get("/downloads").json()["keep"] == {"": 3}


def test_deletes_only_what_was_shown(shop):
    shop.push("a", "1.0", "1.1", "1.2")
    seen = shop.ids("a", "1.0")
    shop.push("a", "1.3")
    assert shop.keep(2, seen).status_code == 409
    shop.world.work()
    assert len(shop.have("a")) == 4 and len(shop.files("a")) == 4 and shop.world.web.get("/downloads").json()["keep"] == {"": 0}


def test_deleting_asks_who_you_are(shop):
    shop.push("a", "1.0", "1.1", "1.2")
    shop.world.site.verified = False
    assert shop.keep(10).status_code == 200  # 不删东西的不用
    assert shop.keep(2, shop.ids("a", "1.0")).status_code == 428 and shop.keep(2).status_code == 409
    assert shop.world.web.post(f"/downloads/versions/{shop.ids('a', '1.0')[0]}/remove").status_code == 428
    assert len(shop.have("a")) == 3


@pytest.mark.parametrize("body", [{"versions": 1}, {"versions": 101}, {"versions": -1}, {"versions": None}, {"project": "../a", "versions": 2}, {}])
def test_bad_numbers(world, body):
    assert world.web.post("/downloads/keep", json=body).status_code == 422


def test_unknown_project(world):
    assert world.web.post("/downloads/keep", json={"project": "nobody", "versions": 3}).status_code == 404


def test_one_bad_channel_does_not_stop_the_rest(shop):
    from eavekit_downloads.store import channel
    shop.push("a", "1.0", "1.1", "1.2")
    shop.push("b", "1.0", "1.1", "1.2")
    with shop.world.site.session() as db:
        was = shop.channel("a")["id"]
        db.execute(channel.update().where(channel.c.id == was).values(seal="改过"))
        db.commit()
    assert shop.keep(2, [*shop.ids("a", "1.0"), *shop.ids("b", "1.0")]).status_code == 200
    assert shop.have("b") == ["1.2", "1.1"] and len(shop.have("a")) == 3
    shop.world.work()
    assert "与确认时不一致" in shop.channel("a")["problem"]


def test_delete_one_by_hand(shop):
    shop.push("a", "1.0", "1.1", "1.2")
    drop = lambda id: shop.world.web.post(f"/downloads/versions/{id}/remove")
    assert drop(shop.channel("a")["current"]).status_code == 409 and drop(99).status_code == 404
    assert drop(shop.ids("a", "1.1")[0]).status_code == 200
    assert shop.have("a") == ["1.2", "1.0"] and shop.files("a") == ["p-1.0.json", "p-1.2.json"]
    # 没传完的也删得掉，传到一半的文件一起清
    body, door = b"x" * 10, shop.doors["a", "presets"]
    file = {"name": "p-2.0.json", "size": 10, "sha256": hashlib.sha256(body).hexdigest()}
    id = door.post("/downloads/push", json={"channel": "presets", "plain": json.dumps({"version": "2.0"}), "files": [file]}).json()["id"]
    door.post("/downloads/push/part", params={"id": id, "sha256": file["sha256"], "at": 0}, content=body[:4])
    assert drop(id).status_code == 200 and shop.have("a") == ["1.2", "1.0"]
    assert not [p for p in (shop.world.root / "tmp").rglob("*") if p.is_file() and p.name != "lock"]
