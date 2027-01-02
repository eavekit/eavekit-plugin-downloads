import base64
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
from datetime import timedelta
from pathlib import Path

import pytest
import uvicorn
from eavekit import testing
from fastapi import FastAPI, Response
from hub import Key, make, upload
from sqlalchemy import update

from eavekit_downloads import Downloads, shelf
from eavekit_downloads.manifest import PLAIN, SIGNED, SUMS, clean_key, open_signed
from eavekit_downloads.store import channel, version

KINDS = [SUMS, PLAIN, SIGNED]


def send(world, id, sha256, body, at=0):
    return world.web.post("/downloads/parts", json={"id": id, "sha256": sha256, "at": at, "data": base64.b64encode(body).decode()})


# ---------------- 自动取 ----------------


def test_follows_releases_and_keeps_two(world):
    assert world.add().status_code == 200
    for v in ("1.9.0", "1.10.0", "1.11.0"):
        signed, files = world.release(v)
        world.work()
        assert world.now() == v
    home = world.root / "dl/app/release"
    assert (home / SIGNED).read_bytes() == signed
    assert (home / PLAIN).read_bytes() == base64.b64decode(json.loads(signed)["payload"])
    assert (home / SUMS).read_text().splitlines() == [f"{hashlib.sha256(b).hexdigest()}  {n}" for n, b in files.items()]
    assert all((home / n).read_bytes() == b for n, b in files.items())
    assert world.names() == sorted(["app-1.10.0.apk", "app-1.10.0.exe", "app-1.11.0.apk", "app-1.11.0.exe", *KINDS])
    assert home.stat().st_mode & 0o777 == 0o755 and (home / PLAIN).stat().st_mode & 0o777 == 0o644
    assert not world.look()["problem"] and world.checks() == {}


def test_nothing_new_asks_only_for_the_manifest(world):
    world.add()
    world.release("1.0.0")
    world.work()
    world.hub.asked.clear()
    world.work()
    assert [p.rsplit("/", 1)[1] for p in world.hub.asked] == [SIGNED]


def test_never_goes_back_by_itself(world):
    world.add()
    world.release("1.1.0")
    world.work()
    world.release("1.0.9")
    world.work()
    assert world.now() == "1.1.0"


def test_branch(world):
    world.add(follow="branch", place="release")
    world.release("1.0.0", "raw/me/app/release")
    world.work()
    assert world.now() == "1.0.0"


def test_goes_on_after_a_break(world):
    world.add()
    body = b"x" * 900_000
    world.release("1.0.0", files={"app-1.0.0.apk": body})
    world.hub.cut = 300_000
    world.work()
    assert world.now() is None and "下载中断" in world.look()["problem"]
    world.work()
    assert world.now() == "1.0.0" and world.hub.ranges == [300_000]
    assert (world.root / "dl/app/release/app-1.0.0.apk").read_bytes() == body
    assert not list((world.root / "tmp").glob("*.get"))


BAD = [("key", "签名无效"), ("body", "不一致"), ("name", "名称无效"), ("channel", "beta 渠道"), ("again", "版本号未变"), ("clash", "请在文件名中加入版本号")]


@pytest.mark.parametrize("how, why", BAD)
def test_bad_ones_change_nothing(world, how, why):
    world.add()
    world.release("1.0.0", files={"app.apk": b"one"})
    world.work()
    before = {n: (world.root / "dl/app/release" / n).read_bytes() for n in world.names()}
    home = "site/me/app/releases/latest/download"
    if how == "key":
        world.key, mine = Key(), world.key
        world.release("1.1.0")
        world.key = mine
    elif how == "body":
        _, files = world.release("1.1.0")
        (world.hub.folder / home / "app-1.1.0.apk").write_bytes(b"y" * len(files["app-1.1.0.apk"]))
    elif how == "name":
        signed, _ = make(world.key, "1.1.0", files={"../../../evil.apk": b"x"})
        (world.hub.folder / home / SIGNED).write_bytes(signed)
    elif how == "channel":
        world.release("1.1.0", channel="beta")
    elif how == "again":
        world.release("1.0.0", files={"app.apk": b"two"})
    else:
        world.release("1.1.0", files={"app.apk": b"two"})
    world.work()
    assert world.now() == "1.0.0" and why in world.look()["problem"]
    assert {n: (world.root / "dl/app/release" / n).read_bytes() for n in world.names()} == before
    assert why in world.checks()["downloads app/release"]


def test_notes_may_change(world):
    world.add()
    world.release("1.0.0")
    world.work()
    signed, _ = world.release("1.0.0", notes="改了错字")
    world.work()
    assert (world.root / "dl/app/release" / SIGNED).read_bytes() == signed and len(world.look()["versions"]) == 1


def test_offline_waits_a_day_before_telling(world):
    world.add()
    world.work()
    assert world.look()["problem"] == "文件不存在" and world.checks() == {}
    world.site.clock += timedelta(hours=25)
    world.work()
    assert "downloads app/release" in world.checks()
    world.release("1.0.0")
    world.work()
    assert world.checks() == {}


def test_puts_back_what_was_lost(world):
    world.add()
    world.release("1.0.0")
    world.work()
    before = world.names()
    home = world.root / "dl/app/release"
    (home / "app-1.0.0.apk").unlink()
    (home / SIGNED).write_text("{}")
    world.work()
    assert world.names() == before and (home / SIGNED).stat().st_size > 100


def test_stays_on_github(world):
    world.add()
    world.hub.turn["/site/me/app/releases/latest/download/" + SIGNED] = "http://169.254.169.254/x"
    world.work()
    assert "其他网站" in world.look()["problem"]


def test_no_room(world, monkeypatch):
    world.add()
    world.release("1.0.0")
    with monkeypatch.context() as m:
        m.setattr(world.plugin.downloads, "limit", lambda: 1000)
        world.work()
        assert "总容量上限" in world.look()["problem"]
    monkeypatch.setattr(shelf, "SPARE", 1 << 60)
    world.work()
    assert "磁盘" in world.look()["problem"] and world.now() is None


def test_mirrors_first_and_not_trusted(world):
    world.add()
    here = world.hub.here
    world.site.stored["downloads_mirrors"] = [f"{here}/bad", f"{here}/good/", f"{here}/never"]
    where = f"{here}/site/me/app/releases/latest/download".removeprefix("http://")
    fake = lambda name: f"{name}/http:/{where}"  # 存成文件夹时两条斜线并成一条
    world.release("1.0.0", fake("good"))
    signed, files = make(Key(), "9.0.0")  # 改过内容的镜像
    upload(world.hub.folder / fake("bad"), signed, files)
    world.work()
    assert world.now() == "1.0.0" and not world.look()["problem"]
    assert not any("never" in p for p in world.hub.asked)
    # 镜像停在旧版，GitHub 上有新的，照样换得到
    world.site.stored["downloads_mirrors"] = [f"{here}/good/"]
    world.release("1.1.0")
    world.work()
    assert world.now() == "1.1.0"
    # 只剩给错的，说一声，但不当成出事
    world.site.stored["downloads_mirrors"] = [f"{here}/bad"]
    (world.hub.folder / "site/me/app/releases/latest/download" / SIGNED).unlink()
    world.work()
    assert world.look()["problem"] and world.checks() == {}


def test_too_slow_is_left_for_next_time(world):
    world.add()
    world.release("1.0.0", files={"app-1.0.0.apk": b"x" * 20_000})
    world.hub.wait, world.hub.patience = 0.1, 0.3
    world.work()
    assert "速度过慢" in world.look()["problem"] and 0 < next((world.root / "tmp").glob("*.get")).stat().st_size < 20_000
    world.hub.wait = 0
    world.work()
    assert world.now() == "1.0.0"


# ---------------- 推送 ----------------


def test_push(world):
    world.add(follow="none", repo="", keys=[world.key.public])
    door = world.token()
    signed, files = make(world.key, "1.0.0")
    assert world.push(door, signed, files).json() == {"version": "1.0.0"}
    assert world.now() == "1.0.0" and (world.root / "dl/app/release" / SIGNED).read_bytes() == signed
    assert world.look()["versions"][0]["by"] == "push" and world.web.get("/downloads").json()["tokens"][0]["used"]
    assert world.push(door, signed, files).json()["id"] == 0  # 再推一遍，不用传
    assert world.push(door, *make(world.key, "0.9.0")).json()["now"] == "1.0.0"  # 旧的不换
    world.work()
    assert world.now() == "1.0.0" and not world.look()["problem"] and world.hub.asked == []
    # 退回以后，再推同一版也不换回来
    world.push(door, *make(world.key, "1.1.0"))
    old = next(v["id"] for v in world.look()["versions"] if v["version"] == "1.0.0")
    world.web.post(f"/downloads/versions/{old}/use")
    assert world.push(door, *make(world.key, "1.1.0")).json()["id"] == 0 and world.now() == "1.0.0"


def test_push_goes_on_and_finds_lost_files(world):
    world.add(follow="none")
    door = world.token()
    signed, files = make(world.key, "1.0.0", files={"a-1.apk": b"0123456789"})
    ask = lambda: door.post("/downloads/push", json={"channel": "release", "signed": signed.decode()}).json()
    got = ask()
    which = got["files"][0]["sha256"]
    part = lambda at, body: door.post("/downloads/push/part", params={"id": got["id"], "sha256": which, "at": at}, content=body)
    assert part(0, b"0123").json() == {"have": 4} and part(0, b"0123").status_code == 409
    assert door.post("/downloads/push/have", params={"id": got["id"], "sha256": which}).json() == {"have": 4}
    got = ask()
    id = got["id"]
    assert got["files"][0]["have"] == 4
    assert door.post(f"/downloads/push/{id}/done").status_code == 409 and world.now() is None
    assert part(4, b"456789").json() == {"have": 10}
    assert door.post(f"/downloads/push/{id}/done").status_code == 200
    assert door.post(f"/downloads/push/{id}/done").json() == {"version": "1.0.0"}  # 回信丢了，再问一遍
    (world.root / "dl/app/release/a-1.apk").unlink()
    world.work()
    assert "重新推送" in world.checks()["downloads app/release"]
    world.push(door, signed, files)
    world.work()
    assert world.checks() == {} and "a-1.apk" in world.names()


def test_push_plain_files(world):
    world.add(name="presets", follow="none", keys=[])
    door = world.token("presets")
    for v in ("0.1.0", "0.2.0", "0.3.0"):
        plain, body, name = json.dumps({"version": v}), f"presets {v}".encode(), f"snapshot/presets-{v}.json"
        file = {"name": name, "size": len(body), "sha256": hashlib.sha256(body).hexdigest()}
        got = door.post("/downloads/push", json={"channel": "presets", "plain": plain, "files": [file]}).json()
        door.post("/downloads/push/part", params={"id": got["id"], "sha256": file["sha256"], "at": 0}, content=body)
        assert door.post(f"/downloads/push/{got['id']}/done").json() == {"version": v}
    assert world.names("dl/app/presets") == ["snapshot/presets-0.2.0.json", "snapshot/presets-0.3.0.json", PLAIN]
    for name in ("../x.json", "/x.json", "a//b.json", "a/b/c.json", "a.json/b.json", "version.json/x.json", "x.apk", "a/x.exe", PLAIN):
        assert door.post("/downloads/push", json={"channel": "presets", "plain": '{"version": "9"}', "files": [file | {"name": name}]}).status_code == 409
    old = world.look(name="presets")["versions"][1]
    assert world.web.post(f"/downloads/versions/{old['id']}/use").status_code == 200 and world.now(name="presets") == "0.2.0"


@pytest.mark.parametrize("how, why", [b for b in BAD if b[0] != "body"])
def test_push_refuses_bad_ones(world, how, why):
    world.add(follow="none")
    door = world.token()
    world.push(door, *make(world.key, "1.0.0", files={"app.apk": b"one"}))
    before = world.names()
    signed, files = {
        "key": lambda: make(Key(), "1.1.0"), "name": lambda: make(world.key, "1.1.0", files={"../../evil": b"x"}), "channel": lambda: make(world.key, "1.1.0", channel="beta"),
        "again": lambda: make(world.key, "1.0.0", files={"app.apk": b"two"}), "clash": lambda: make(world.key, "1.1.0", files={"app.apk": b"two"}),
    }[how]()
    got = world.push(door, signed, files)
    assert got.status_code == 409 and why in got.json()["detail"]
    assert world.names() == before and world.now() == "1.0.0"


def test_token_only_opens_its_own_door(world):
    world.add(follow="none")
    world.add(name="beta", follow="none")
    world.add(project="other", follow="none")
    mine, other = world.token(), world.token(project="other")
    signed, files = make(world.key, "1.0.0", channel="beta")
    assert world.push(mine, signed, files, channel="beta").status_code == 403
    got = mine.post("/downloads/push", json={"channel": "release", "signed": make(world.key, "1.0.0")[0].decode()}).json()
    file = got["files"][0]
    for door, code in ((other, 404), (world.lab.client(), 401), (world.lab.client(authorization="Bearer x"), 401), (world.web, 401)):
        assert door.post("/downloads/push/part", params={"id": got["id"], "sha256": file["sha256"], "at": 0}, content=b"x").status_code == code
        assert door.post("/downloads/push/have", params={"id": got["id"], "sha256": file["sha256"]}).status_code == code
        assert door.post(f"/downloads/push/{got['id']}/done").status_code == code
    assert mine.get("/downloads").status_code == 401  # 凭据不能当登录用
    tokens = world.web.get("/downloads").json()["tokens"]
    assert "hash" not in tokens[0] and len(tokens) == 2
    world.web.post(f"/downloads/tokens/{tokens[0]['id']}/remove")
    assert world.push(mine, *make(world.key, "1.0.0")).status_code == 401
    # 删掉渠道，管它的凭据也没了
    world.web.post(f"/downloads/channels/{world.look('other')['id']}/remove")
    world.add(project="other", follow="none")
    assert world.push(other, *make(world.key, "1.0.0")).status_code == 401


def test_other_channel_cannot_swap_a_package(world):
    """拿没有签名的渠道的凭据，报上真包的 SHA-256、大小多写 1 字节，传一份假的。"""
    world.add(follow="none")
    world.add(project="other", name="data", follow="none", keys=[])
    real = b"real package" * 10
    signed, files = make(world.key, "1.0.0", files={"a-1.apk": real})
    sha256, evil = hashlib.sha256(real).hexdigest(), world.token("data", project="other")
    file = {"name": "x.json", "size": len(real) + 1, "sha256": sha256}
    got = evil.post("/downloads/push", json={"channel": "data", "plain": '{"version": "1"}', "files": [file]}).json()
    evil.post("/downloads/push/part", params={"id": got["id"], "sha256": sha256, "at": 0}, content=b"e" * len(real))
    door = world.token()
    assert door.post("/downloads/push", json={"channel": "release", "signed": signed.decode()}).json()["files"][0]["have"] == 0
    # 就算 tmp/ 里真的被塞了假的，公开之前也会再算一遍
    id = door.post("/downloads/push", json={"channel": "release", "signed": signed.decode()}).json()["id"]
    fake = world.root / "tmp" / f"{world.look()['id']}-{sha256}.put"
    fake.write_bytes(b"e" * len(real))
    assert door.post(f"/downloads/push/{id}/done").status_code == 409 and world.names() == [] and not fake.exists()
    # 公开目录里剩着同名同大小的，也不算数
    (world.root / "dl/app/release/a-1.apk").write_bytes(b"e" * len(real))
    assert world.push(door, signed, files).status_code == 200
    assert (world.root / "dl/app/release/a-1.apk").read_bytes() == real


def test_file_list_in_the_database_is_not_trusted(world):
    world.add(follow="none")
    door = world.token()
    world.push(door, *make(world.key, "1.0.0", files={"a-1.apk": b"good"}))
    before = (world.root / "dl/app/release" / SUMS).read_bytes()
    with world.site.session() as db:
        db.execute(update(version).values(files=[{"name": "a-1.apk", "size": 4, "sha256": "0" * 64}]))
        db.commit()
    world.work()
    assert (world.root / "dl/app/release" / SUMS).read_bytes() == before
    assert world.web.post(f"/downloads/versions/{world.look()['current']}/use").status_code == 200
    assert world.names() == sorted(["a-1.apk", *KINDS])


def test_token_cannot_fill_the_disk(world):
    world.add(name="data", follow="none", keys=[])
    door = world.token("data")
    offer = lambda n, plain="": door.post("/downloads/push", json={
        "channel": "data", "plain": plain or json.dumps({"version": f"1.{n}"}), "files": [{"name": f"{n}.json", "size": 9, "sha256": f"{n:064}"}]})
    for n in range(9):
        got = offer(n).json()
        door.post("/downloads/push/part", params={"id": got["id"], "sha256": f"{n:064}", "at": 0}, content=b"x")
    assert [v["version"] for v in world.look(name="data")["versions"]] == ["1.8", "1.7", "1.6"] and len(list((world.root / "tmp").glob("*.put"))) == 3
    big = json.dumps({"version": "2", "x": "a" * (64 << 10)})
    assert offer(9, big).status_code == 422 and offer(9, json.dumps({"version": "2", "x": "字" * (30 << 10)}, ensure_ascii=False)).status_code == 409
    world.web.post(f"/downloads/tokens/{world.web.get('/downloads').json()['tokens'][0]['id']}/remove")
    assert world.look(name="data")["versions"] == [] and not list((world.root / "tmp").glob("*.put"))


def test_way_back_from_a_huge_version(world):
    world.add(follow="none")
    door = world.token()
    for v in ("1.0.0", "20261225"):
        world.push(door, *make(world.key, v))
    world.web.post(f"/downloads/versions/{world.look()['versions'][1]['id']}/use")
    assert world.push(door, *make(world.key, "1.1.0")).json()["skip"] == "20261225"
    world.web.post(f"/downloads/channels/{world.look()['id']}/forget")
    assert world.push(door, *make(world.key, "1.1.0")).json() == {"version": "1.1.0"}


def test_push_into_closed_or_changed(world):
    world.add(follow="none")
    door, c = world.token(), world.look()["id"]
    signed, files = make(world.key, "1.0.0", files={"a-1.apk": b"good"})
    got = door.post("/downloads/push", json={"channel": "release", "signed": signed.decode()}).json()
    door.post("/downloads/push/part", params={"id": got["id"], "sha256": got["files"][0]["sha256"], "at": 0}, content=b"good")
    world.web.post(f"/downloads/channels/{c}/switch", json={"open": False})
    assert door.post(f"/downloads/push/{got['id']}/done").status_code == 409
    assert world.push(door, signed, files).status_code == 409 and world.now() is None and not world.names("off/app/release")
    assert door.post("/downloads/push/part", params={"id": got["id"], "sha256": got["files"][0]["sha256"], "at": 0}, content=b"x" * (2 << 20 | 1)).status_code == 413


def test_push_script(world, tmp_path):
    """真的开一个服务，跑一遍 tools/push.py。中间掉一次回信，看它会不会接着传。"""
    world.add(follow="none")
    token = world.token().headers["authorization"].removeprefix("Bearer ")
    signed, files = make(world.key, "1.0.0", files={"a-1.apk": bytes(range(256)) * 10_000, "b-1.exe": b"b" * 10})
    upload(tmp_path / "dist", signed, files)
    lost = []

    outer = FastAPI()
    outer.mount("/v1", world.lab.app)

    @outer.middleware("http")
    async def lose(request, go):
        answer = await go(request)
        if request.url.path.endswith("/part") and request.query_params["at"] == str(1 << 20) and not lost:
            lost.append(1)
            return Response("{}", 502)
        return answer

    server = uvicorn.Server(uvicorn.Config(outer, port=0, log_level="error"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    run = lambda: subprocess.run([sys.executable, Path(__file__).parents[1] / "tools/push.py", "--to", f"http://127.0.0.1:{port}/v1", "--channel", "release", tmp_path / "dist"],
                                 env={**os.environ, "DOWNLOADS_TOKEN": token, "NO_PROXY": "*", "PYTHONIOENCODING": "utf-8"}, capture_output=True, text=True)
    try:
        first, again = run(), run()
        upload(tmp_path / "dist", *make(world.key, "0.9.0"))
        older = run()
    finally:
        server.should_exit = True
        thread.join()
    assert first.returncode == 0 and "1.0.0 已经公开" in first.stdout and lost, first.stdout + first.stderr
    assert again.returncode == 0 and "不用传" in again.stdout
    assert older.returncode == 1 and "没有换" in older.stderr
    assert (world.root / "dl/app/release/a-1.apk").read_bytes() == files["a-1.apk"]


def test_sign_script(tmp_path):
    """r、s 的长短每次不同，多签几次才碰得到。"""
    openssl = lambda *a, **k: subprocess.run(["openssl", *a], capture_output=True, text=True, check=True, **k).stdout
    key = openssl("ecparam", "-name", "prime256v1", "-genkey", "-noout")
    public = clean_key(openssl("ec", "-pubout", input=key))
    spec = importlib.util.spec_from_file_location("sign", Path(__file__).parents[1] / "tools/sign.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    for n in range(100):
        plain = json.dumps({"channel": "x", "version": f"1.{n}", "files": {"a": {"name": "a", "size": 1, "sha256": "0" * 64}}}).encode()
        signed = {"payload": base64.b64encode(plain).decode(), "signature": base64.b64encode(tool.sign(plain, key)).decode()}
        assert open_signed(json.dumps(signed).encode(), "x", [public]).version == f"1.{n}"
    (tmp_path / "app-1.0.exe").write_bytes(b"app")
    run = [sys.executable, spec.origin, "--channel", "release", "--version", "1.0", tmp_path]
    done = subprocess.run(run, env={**os.environ, "SIGNING_KEY": key, "PYTHONIOENCODING": "utf-8"}, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    got = open_signed((tmp_path / SIGNED).read_bytes(), "release", [public])
    assert [f["name"] for f in got.files] == ["app-1.0.exe"] and got.manifest == (tmp_path / PLAIN).read_bytes()


# ---------------- 来源 ----------------


def test_changed_in_the_database_is_noticed(world):
    world.add()
    world.release("1.0.0")
    world.work()
    other = Key()
    world.release("1.1.0")
    for change in ({"repo": "evil/app"}, {"keys": [other.public]}, {"seal": ""}):
        with world.site.session() as db:
            was = db.execute(channel.select()).one()
            db.execute(update(channel).values(**change))
            db.commit()
            world.plugin.work(db)
            assert world.now() == "1.0.0" and "与确认时不一致" in world.checks()["downloads app/release"]
            db.execute(update(channel).values(repo=was.repo, keys=was.keys, seal=was.seal))
            db.commit()
    world.work()
    assert world.now() == "1.1.0"


def test_changed_manifest_in_the_database_is_not_shown(world):
    world.add()
    world.release("1.0.0")
    world.work()
    signed, _ = make(Key(), "9.9.9")
    with world.site.session() as db:
        db.execute(update(version).values(signed=signed))
        db.commit()
    world.work()
    assert "签名无效" in world.look()["problem"] and (world.root / "dl/app/release" / SIGNED).read_bytes() != signed


def test_change_source(world):
    world.add()
    world.release("1.0.0")
    world.work()
    new = Key()
    assert "旧公钥" in world.add(keys=[new.public]).json()["detail"]
    assert world.add(keys=[world.key.pem, new.pem]).status_code == 200
    assert world.add(follow="none", keys=[]).status_code == 409
    old, world.key = world.key, new
    world.release("1.1.0")
    world.work()
    assert world.now() == "1.1.0" and len(world.look()["prints"]) == 2
    assert "旧公钥" in world.add(keys=[old.public]).json()["detail"]
    assert [t for _, k, t in world.site.notices if k == "downloads.source"] == ["已添加 app 的 release 的下载来源", "已更改 app 的 release 的下载来源"]


@pytest.mark.parametrize("change", [
    {"repo": "https://evil.example/x"}, {"repo": "me/.."}, {"repo": "me"}, {"keys": []}, {"keys": ["abc"]}, {"project": "../x"}, {"name": "Release"},
    {"follow": "branch", "place": "../main"}, {"follow": "branch"}, {"follow": "none", "keys": ["abc"]},
])
def test_bad_sources(world, change):
    assert world.add(**change).status_code in (400, 422)
    assert world.web.get("/downloads").json()["channels"] == []


# ---------------- 手动 ----------------


def test_back_and_forward(world):
    world.add()
    for v in ("1.0.0", "1.1.0"):
        world.release(v)
        world.work()
    old = next(v["id"] for v in world.look()["versions"] if v["version"] == "1.0.0")
    assert world.web.post(f"/downloads/versions/{old}/use").status_code == 200
    world.work()  # GitHub 上还是 1.1.0，不能又换回来
    assert world.now() == "1.0.0" and world.look()["skip"] == "1.1.0"
    assert json.loads((world.root / "dl/app/release" / PLAIN).read_bytes())["version"] == "1.0.0"
    world.release("1.1.1")
    world.work()
    assert world.now() == "1.1.1" and world.look()["skip"] == ""


def test_by_hand(world):
    world.add()
    world.release("1.0.0")
    world.work()
    c = world.look()["id"]
    signed, files = make(world.key, "2.0.0")
    got = world.web.post(f"/downloads/channels/{c}/offer", json={"signed": signed.decode()}).json()
    assert [f["have"] for f in got["files"]] == [0, 0]
    assert "缺少文件" in world.web.post(f"/downloads/versions/{got['id']}/use").json()["detail"]
    for f in got["files"]:
        body = files[f["name"]]
        assert send(world, got["id"], f["sha256"], body[:700]).json() == {"have": 700}
        assert send(world, got["id"], f["sha256"], body[:700]).status_code == 409
        assert send(world, got["id"], f["sha256"], body[700:], 700).json() == {"have": len(body)}
    assert world.now() == "1.0.0" and "app-2.0.0.apk" not in world.names()
    world.work()  # 还没点换，自动取不会替他换，也不会清掉
    assert world.web.post(f"/downloads/versions/{got['id']}/use").status_code == 200
    world.work()  # GitHub 上还是旧的，不往回退
    assert world.now() == "2.0.0" and "app-2.0.0.apk" in world.names()


def test_by_hand_refuses(world):
    world.add()
    c = world.look()["id"]
    offer = lambda signed: world.web.post(f"/downloads/channels/{c}/offer", json={"signed": signed.decode()})
    assert "签名无效" in offer(make(Key(), "1.0.0")[0]).json()["detail"]
    assert offer(b"{}").status_code == 400
    assert send(world, 1, "0" * 64, b"x").status_code == 404
    got = offer(make(world.key, "1.0.0", files={"a.apk": b"good"})[0]).json()
    assert send(world, got["id"], got["files"][0]["sha256"], b"toolong").status_code == 409
    assert "不一致" in send(world, got["id"], got["files"][0]["sha256"], b"evil").json()["detail"]
    assert send(world, got["id"], got["files"][0]["sha256"], b"good").json() == {"have": 4}
    world.site.clock += timedelta(days=2)
    world.work()
    assert world.look()["versions"] == []


def test_other_plugins_can_hand_in_but_not_switch(world):
    world.add()
    signed, files = make(world.key, "1.0.0", files={"a.apk": b"good"})
    door = world.lab.kit.service("downloads.publish")
    with world.site.session() as db:
        got = door.offer(db, world.look()["id"], signed)
        db.commit()
        assert door.put(db, got["id"], got["files"][0]["sha256"], 0, b"good") == 4
    assert world.now() is None and not hasattr(door, "use")


def test_close_open_remove(world):
    world.add()
    world.release("1.0.0")
    world.work()
    c, before = world.look()["id"], world.names()
    world.web.post(f"/downloads/channels/{c}/switch", json={"open": False})
    assert not (world.root / "dl/app/release").exists() and world.names("off/app/release") == before
    world.release("1.1.0")
    world.work()
    assert world.now() == "1.0.0"
    world.web.post(f"/downloads/channels/{c}/switch", json={"open": True})
    assert world.names() == before
    assert world.web.post(f"/downloads/channels/{c}/remove").json()["channels"] == []
    assert not (world.root / "dl/app").exists() and not (world.root / "off/app").exists()


# ---------------- 数下载 ----------------


def test_counts(world, tmp_path):
    world.add()
    world.release("1.0.0", files={"app-1.0.0.apk": b"x" * 1000})
    world.work()
    log = tmp_path / "access.log"
    line = lambda path, status, size, day=25: f'1.2.3.4 - - [{day}/Dec/2026:01:00:00 +0000] "GET {path} HTTP/2.0" {status} {size} "-" "x"\n'
    apk = "/dl/app/release/app-1.0.0.apk"
    log.write_text(line(apk, 200, 1000) + line(apk, 206, 500) + line(apk, 206, 500) + line(apk, 429, 20) + line(apk, 404, 1000)
                   + line("/dl/app/release/nothing.apk", 200, 1000) + line("/dl/app/release/version.json", 200, 9) + line("/x" + apk, 200, 1000) + "乱写的一行\n")
    world.site.stored["downloads_log"] = str(log)
    count = lambda: world.plugin.tally(world.site.session())
    count()
    count()
    c = world.look()
    assert (c["times"], c["refused"], c["versions"][0]["files"][0]["times"]) == (2, 1, 2)
    with log.open("a") as f:
        f.write(line(apk, 200, 1000))
    log.rename(tmp_path / "access.log.1")
    log.write_text(line(apk, 200, 1000))
    count()
    assert world.look()["times"] == 4
    log.unlink()
    count()
    assert "downloads log" in world.checks()


# ---------------- 谁能进 ----------------


def test_who(world):
    world.add()
    world.release("1.0.0")
    world.work()
    c = world.look()
    source = {"project": "a", "name": "b", "repo": "me/app", "follow": "latest", "keys": [world.key.public]}
    ways = [("/channels", source, True), ("/fetch", None, False), (f"/channels/{c['id']}/forget", None, False), (f"/channels/{c['id']}/switch", {"open": True}, False),
            (f"/channels/{c['id']}/offer", {"signed": "{}"}, True),
            ("/tokens", {"project": "app", "names": ["release"]}, True), ("/tokens/99/remove", None, False),
            ("/parts", {"id": 1, "sha256": "0" * 64, "at": 0, "data": ""}, False), (f"/versions/{c['current']}/use", None, True), ("/keep", {"versions": 2, "gone": [1]}, True),
            ("/versions/99/remove", None, True),  (f"/channels/{c['id']}/remove", None, True)]
    assert world.lab.client().get("/downloads").status_code == 401 and world.lab.client("").get("/downloads").status_code == 403
    world.site.verified = False
    for path, body, careful in ways:
        assert world.lab.client().post("/downloads" + path, json=body).status_code == 401
        assert world.lab.client("downloads:read").post("/downloads" + path, json=body).status_code == 403
        assert (world.web.post("/downloads" + path, json=body).status_code == 428) == careful, path
    assert world.look()["current"] == c["current"] and world.look()["open"]


def test_works_without_optional_things(tmp_path):
    site = testing.Site(tmp_path, ("storage", "step_up"))
    site.stored = {"downloads_url": "", "downloads_space": 2048, "downloads_mirrors": [], "downloads_log": ""}
    with testing.lab(tmp_path, Downloads(), site=site) as lab:
        assert lab.client("downloads:read").get("/downloads").json()["channels"] == []


def test_in_english(world):
    """存的是中文，英文的人看到英文。失败原因、通知、报错和单独打开的测试页都一样。"""
    world.site.languages = ("zh-CN", "en")
    en = world.lab.client("downloads:read downloads:manage", **{"Accept-Language": "en"})
    assert world.add().status_code == 200
    world.work()
    told = {"zh": world.look()["problem"], "en": en.get("/downloads").json()["channels"][0]["problem"]}
    assert told == {"zh": "文件不存在", "en": "Couldn't find the file"}
    assert en.post("/downloads/channels/99/remove").json()["detail"] == "Couldn't find this channel"
    bad = {"project": "app", "name": "beta", "repo": "", "follow": "latest", "keys": []}
    assert en.post("/downloads/channels", json=bad).json()["detail"] == "Enter the repository as “owner/repository”"
    assert "至少保留 2 个版本" not in en.post("/downloads/keep", json={"project": "", "versions": 1}).text
    page = en.get("/downloads/lines/here").text
    assert '<html lang="en">' in page and "Route test from this device" in page and '"name": "Direct"' in page and "@" not in page.split("<script")[0]
    assert "本设备线路测试" in world.web.get("/downloads/lines/here").text
