"""线路清单：后台改了马上对外，坏地址进不来，软件那一份照同一组例子读。"""
import contextlib
import importlib.util
import json
import re
import socket
import threading
import time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from eavekit_downloads import hub
from eavekit_downloads import lines as ours

TOOLS = Path(__file__).parent.parent / "tools"
CASES = json.loads((TOOLS / "lines_cases.json").read_text("utf-8"))


@pytest.fixture(scope="module")
def tool():
    spec = importlib.util.spec_from_file_location("lines_tool", TOOLS / "lines.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def public(world):
    return json.loads((world.root / "dl/lines.json").read_text("utf-8"))


def look(world):
    return world.web.get("/downloads").json()["lines"]


def github(some):
    return next(s for s in some if s["id"] == "github")


def save(world, change=lambda some: None, version=None):
    told = look(world)
    change(told["sources"])
    return world.web.post("/downloads/lines", json={"version": told["version"] if version is None else version, "sources": told["sources"]})


def mirror(id="a.example.cn", url="https://a.example.cn/{url}", **more):
    return {"id": id, "name": id, "urls": {"release": url}, **more}


def only(*mirrors):
    """只留 GitHub 的这几个镜像，别的来源不留。"""
    def change(some):
        some[:] = [s for s in some if s["id"] in ("site", "github")]
        github(some)["mirrors"] = list(mirrors)
    return change


def test_starts_with_ours_and_the_programs_can_read_it(world, tool):
    world.work()
    told = public(world)
    assert tool.read(json.dumps(told)) == told  # 一个字不差，没有被跳过的
    assert [s["id"] for s in told["sources"]] == [s["id"] for s in ours.OURS["sources"]] and told["sources"][0]["bases"] == {"file": "https://www.example.com/dl/"}
    assert "sample" not in json.dumps(told) and (world.root / "dl/lines.json").stat().st_mode & 0o777 == 0o644
    assert {k: v[0] for k, v in tool.PROBE.items()} == ours.PROBE == told["probe"]
    given = json.loads((TOOLS / "lines.json").read_text("utf-8"))  # 给各项目内置的，只有官网的地址不一样
    given["sources"][0]["bases"] = told["sources"][0]["bases"]
    assert given == told
    assert save(world).status_code == 200  # 自带的那份自己也过得了检查


def test_change_goes_public_at_once(world, tool):
    first = look(world)["version"]
    got = save(world, only(mirror(), mirror("b.example.cn", "https://b.example.cn/gh/{url}", open=False)))
    assert got.status_code == 200, got.text
    told = public(world)
    assert told["version"] == first + 1 and tool.read(json.dumps(told)) == told
    assert [s["id"] for s in told["sources"]] == ["site", "github"] and [m["id"] for m in github(told["sources"])["mirrors"]] == ["a.example.cn"]
    assert [m["open"] for m in github(got.json()["lines"]["sources"])["mirrors"]] == [True, False]
    world.work()
    assert public(world) == told
    assert "downloads.lines" in [a[1] for a in world.site.audits]
    assert save(world, lambda some: github(some).update(open=False)).status_code == 200
    assert [s["id"] for s in public(world)["sources"]] == ["site"]
    world.site.stored["downloads_url"] = ""
    world.work()
    assert public(world)["sources"] == []


def test_two_people_editing(world):
    seen = look(world)["version"]
    assert save(world, version=seen).status_code == 200 and save(world, version=seen).status_code == 409


@pytest.mark.parametrize("url", ["http://a.example.cn/{url}", "https://me@a.example.cn/{url}", "https://a.example.cn:8443/{url}", "https://10.0.0.1/{url}", "https://localhost/{url}",
                                 "https://a.example.cn/{url}?x=1", "https://a.example.cn/{url}{url}", "https://a.example.cn/?u={url}", "https://[::1]/{url}",
                                 "https://a.example.cn/二/{url}", "{url}", "https://a.example.cn/"])
def test_bad_addresses(world, url):
    assert save(world, only(mirror(url=url))).status_code == 400
    assert not (world.root / "dl/lines.json").exists()
    assert world.web.post("/downloads/lines/test", json={"base": "https://github.com/", "sample": "https://github.com/x", "mirror": url}).status_code == 400


def test_other_refusals(world):
    kind = lambda **more: {"zip": {"base": "https://c.example.cn/", **more}}
    for change in (only(mirror(), mirror()), only(mirror("direct")), only({"id": "a", "name": "a", "urls": {}}), only({"id": "a", "name": "a", "urls": {"zip": "https://a.example.cn/{url}"}}),
                   lambda some: some.pop(0), lambda some: some.append(some[1]), lambda some: some[0]["mirrors"].append({"id": "a", "name": "a", "urls": {"file": "https://a.example.cn/{url}"}}),
                   lambda some: some.append({"id": "c", "name": "c", "kinds": kind(base="http://c.example.cn/")}), lambda some: some.append({"id": "c", "name": "c", "kinds": kind(sample="https://d.example.cn/x")})):
        got = save(world, change)
        assert got.status_code == 400, got.text
    big = lambda some: github(some).update(mirrors=[mirror(f"a{i}", f"https://a{i}.example.cn/{{url}}") for i in range(21)])
    assert save(world, big).status_code == 422 == save(world, only(mirror("大写"))).status_code
    reader = world.lab.client("downloads:read")
    assert reader.post("/downloads/lines", json={"version": 1, "sources": []}).status_code == reader.get("/downloads/lines/here").status_code == 403


def test_checking_mirrors(world, monkeypatch):
    save(world, only(mirror(), mirror("b.example.cn", "https://b.example.cn/{url}"), mirror("c.example.cn", "https://c.example.cn/{url}", open=False)))
    asked = []

    def sample(url, sha256):
        asked.append(url)
        return {"ms": 1, "speed": 9, "sha256": sha256, "wrong": "内容校验失败" if "b.example" in url else ""}

    monkeypatch.setattr(world.hub, "sample", sample)

    def check():
        with world.site.session() as db:
            world.plugin.check(db)

    check()
    file = github(ours.OURS["sources"])["kinds"]["release"]["sample"]
    assert sorted(asked) == [f"https://{h}.example.cn/{file}" for h in "ab"]
    good, bad = (look(world)["checks"][f"github/{h}.example.cn/release"] for h in "ab")
    assert good["speed"] == 9 and good["since"] is None and bad["since"] == bad["at"]
    assert not [k for k in world.checks() if "line" in k]
    world.site.clock += timedelta(days=4)
    check()
    assert look(world)["checks"]["github/b.example.cn/release"]["since"] == bad["since"]
    assert [k for k in world.checks() if "line" in k] == ["downloads line github/b.example.cn/release"]
    # 单条测：写了键就记下来，没存过的不记
    ask = {"base": "https://github.com/", "sample": file, "mirror": "https://a.example.cn/{url}"}
    assert world.web.post("/downloads/lines/test", json=ask | {"key": "github/new/release"}).json()["speed"] == 9
    assert "github/new/release" not in look(world)["checks"]
    world.web.post("/downloads/lines/test", json=ask | {"mirror": "", "key": "github//release"})
    assert asked[-1] == file and "github//release" in look(world)["checks"]


def test_only_tells_about_mirrors_that_used_to_work(world, monkeypatch):
    """从服务器一直连不上的，用户那边可能是好的，不告警；以前通、后来不通的才告警。"""
    save(world, only(mirror(), mirror("b.example.cn", "https://b.example.cn/{url}")))
    down = {"b.example"}
    monkeypatch.setattr(world.hub, "sample", lambda url, _: {"ms": 1, "speed": 9, "sha256": "", "wrong": "8 秒没回话" if any(d in url for d in down) else ""})

    def check():
        with world.site.session() as db:
            world.plugin.check(db)
        return [k for k in world.checks() if "line" in k]

    check()
    down.add("a.example")
    world.site.clock += timedelta(hours=6)
    assert check() == []
    world.site.clock += timedelta(days=4)
    assert check() == ["downloads line github/a.example.cn/release"]


@pytest.mark.parametrize("found,told", [
    ({"wrong": "内容校验失败"}, True), ({"wrong": "8 秒没回话"}, False),  # 0.4.1 以前存的，只有文字
    ({"wrong": "Checksum mismatch", "altered": True}, True), ({"wrong": "内容没有下载完", "altered": False}, False),
])
def test_altered_is_told_whatever_the_words(world, monkeypatch, found, told):
    """从来没通过的，只有内容不对才告警。看记下的 altered，不看给人看的文字。"""
    save(world, only(mirror()))
    monkeypatch.setattr(world.hub, "sample", lambda *_: {"ms": 1, "speed": 9, "sha256": ""} | found)
    with world.site.session() as db:
        world.plugin.check(db)
    world.site.clock += timedelta(days=4)
    assert bool([k for k in world.checks() if "line" in k]) is told


def test_checking_does_not_freeze_our_list(world, monkeypatch):
    """只试过、没改过的，插件换了新的默认名单要跟着换。"""
    monkeypatch.setattr(world.hub, "sample", lambda *_: {"ms": 1, "speed": 1, "sha256": "", "wrong": ""})
    with world.site.session() as db:
        world.plugin.check(db)
    monkeypatch.setitem(ours.OURS, "version", 7)
    world.work()
    assert public(world)["version"] == 7 and look(world)["checks"]


def test_sample_really_compares(world, monkeypatch):
    (world.hub.folder / "a.txt").write_bytes(b"hello")
    world.hub.turn["/away"] = "https://127.0.0.1/x"
    sha, here = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824", world.hub.here
    monkeypatch.setattr(hub, "outside", lambda url, real=hub.outside: url.startswith(here) or real(url))
    assert world.hub.sample(f"{here}/a.txt", sha) | {"ms": 0, "speed": 0} == {"ms": 0, "speed": 0, "sha256": sha, "wrong": "", "altered": False}
    assert world.hub.sample(f"{here}/a.txt", "0" * 64) | {"ms": 0, "speed": 0} == {"ms": 0, "speed": 0, "sha256": sha, "wrong": "内容校验失败", "altered": True}
    assert world.hub.sample(f"{here}/none.txt", sha)["wrong"] == "文件不存在"
    assert world.hub.sample(f"{here}/away", sha)["wrong"] == "仅支持公网 https 网站"


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.1.2.3", "192.168.1.1", "169.254.169.254", "100.64.0.1", "::1", "fd00::1", "::ffff:10.0.0.1",
                                "64:ff9b::10.0.0.1", "::10.0.0.1", "::ffff:0:10.0.0.1", "fec0::1", "ff0e::1", "224.0.0.1"])
def test_names_that_lead_inside(world, monkeypatch, ip):
    """域名像外面的，解析到内网，也不连。"""
    monkeypatch.setattr(hub.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("1.1.1.1", 443)), (0, 0, 0, "", (ip, 443))])
    monkeypatch.setattr(hub.socket, "create_connection", lambda *a: pytest.fail("连出去了"))
    assert world.hub.sample("https://a.example.cn/x", "")["wrong"] == "仅支持公网 https 网站"


def test_dripping_headers_are_cut_off(monkeypatch):
    """一个字节一个字节地回，每次都不到时限，加起来也不能超。"""
    near, away = socket.socketpair()
    near.settimeout(1)
    hub.cut(near, 0.3)
    begin = time.monotonic()
    with contextlib.suppress(OSError):
        while time.monotonic() - begin < 5:
            away.send(b"x")
            if near.recv(1) != b"x":
                break
            time.sleep(0.05)
    assert time.monotonic() - begin < 2
    near.close()
    away.close()


def test_the_page_for_my_own_network(world):
    save(world, only(mirror(), mirror("b.example.cn", "https://b.example.cn/{url}", open=False)))
    save(world, lambda some: github(some).update(name="</script><b>"))
    got = world.web.get("/downloads/lines/here")
    rules = got.headers["content-security-policy"]
    nonce = re.search(r"'nonce-([^']+)'", rules).group(1)
    assert rules.startswith("sandbox allow-scripts; default-src 'none'") and "allow-same-origin" not in rules
    assert f'<script nonce="{nonce}">' in got.text and got.text.count("</script>") == 1
    assert "https://a.example.cn/https://github.com/" in got.text and "b.example.cn" not in got.text
    assert nonce not in world.web.get("/downloads/lines/here").text


# ---------------- 快放满了 ----------------


def test_full_stops_and_tells(world, monkeypatch):
    signed, files = world.release("1.0")
    world.add()
    world.work()
    assert "downloads space" not in world.checks()
    monkeypatch.setattr(world.plugin.downloads, "limit", lambda: world.plugin.downloads.shelf.used() + 10)
    assert "存储空间不足" in world.checks()["downloads space"]
    world.release("1.1")
    world.work()
    assert world.now() == "1.0" and "总容量上限" in world.look()["problem"]


# ---------------- 给软件用的那一份 ----------------


@pytest.mark.parametrize("case", CASES["ways"], ids=lambda c: c["说明"])
def test_ways(tool, case):
    got = tool.ways(tool.read(json.dumps(case["list"])), case["urls"])
    assert [{k: w[k] for k in ("id", "url")} for w in got] == case["ways"]


def test_choose(tool):
    found = [{"id": i} for i in ("site", "github", "github/a.example.cn")]
    for case in CASES["choose"]:
        if case["ids"] is None:
            with pytest.raises(LookupError):
                tool.choose(found, case["source"], case["mirror"])
        else:
            assert [w["id"] for w in tool.choose(found, case["source"], case["mirror"])] == case["ids"]


def test_deep_nesting_falls_back(tool):
    good = json.dumps({"schema": 1, "version": 5, "sources": []})
    assert tool.best("[" * 60_000, good)["version"] == 5


def test_refuse_probe_best_order(tool):
    for bad in CASES["refuse"]:
        with pytest.raises(ValueError):
            tool.read(json.dumps(bad))
    for case in CASES["probe"]:
        got = tool.read(json.dumps({"schema": 1, "version": 1, "sources": [], "probe": case.pop("told")}))["probe"]
        assert {k: got[k] for k in case} == case
    text = lambda v: v and json.dumps({"schema": 1, "version": v, "sources": []})
    for case in CASES["best"]:
        assert tool.best(text(case["fetched"]), text(case["saved"]), text(case["built_in"]))["version"] == case["version"], case
    assert tool.best("<html>", None, text(5))["version"] == 5
    for case in CASES["order"]:
        found = [{"id": i} for i in ("site", "github", "github/a.example.cn")]
        assert [w["id"] for w in tool.order(found, case["speeds"])] == case["order"], case


def test_speed(tool, world, monkeypatch):
    probe = {k: v[0] for k, v in tool.PROBE.items()}
    monkeypatch.setattr(tool, "_Https", tool.urllib.request.HTTPRedirectHandler)
    (world.hub.folder / "a.zip").write_bytes(b"x" * 400_000)
    assert tool.speed(f"{world.hub.here}/a.zip", 400_000, probe) > 0
    assert tool.speed(f"{world.hub.here}/a.zip", 400_001, probe) == 0 == tool.speed(f"{world.hub.here}/none", 400_000, probe)
    assert tool.speed(f"{world.hub.here}/a.zip", None, probe) > 0 == tool.speed(f"{world.hub.here}/none", None, probe)
    found = [{"id": "site", "url": "s"}, {"id": "github", "url": "g"}]
    assert [w["id"] for w in tool.fastest(found, 400_000, probe, lambda url, *_: {"s": 1, "g": 9}[url])] == ["github", "site"]
    assert tool.fastest(found, 1000, probe, None) == found


def test_speed_like_the_real_download(tool, monkeypatch):
    """开几条连接就分几段测；到点了没下完按下到的算；不认 Range 的不能分几条。"""
    monkeypatch.setattr(tool, "_Https", tool.urllib.request.HTTPRedirectHandler)
    asked, size = [], 400_000

    class Door(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            asked.append(self.headers["Range"])
            first, last = map(int, self.headers["Range"][6:].split("-"))
            if self.path == "/plain":
                first, last = 0, size - 1
            self.send_response(200 if self.path == "/plain" else 206)
            self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
            self.send_header("Content-Length", str(last - first + 1))
            self.end_headers()
            with contextlib.suppress(OSError):
                for _ in range(first, last + 1, 4096):
                    self.wfile.write(b"x" * min(4096, last + 1 - first))
                    first += 4096
                    if self.path == "/cut":
                        return
                    if self.path == "/slow":
                        time.sleep(0.1)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Door)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        here = f"http://127.0.0.1:{server.server_port}"
        probe = {k: v[0] for k, v in tool.PROBE.items()} | {"timeout_ms": 1000}
        assert tool.speed(f"{here}/fast", size, probe, 4) > 0
        assert sorted(asked) == ["bytes=0-65535", "bytes=131072-196607", "bytes=196608-262143", "bytes=65536-131071"]
        one, four = tool.speed(f"{here}/slow", size, probe), tool.speed(f"{here}/slow", size, probe, 4)
        assert 20_000 < one < 60_000 and four > one * 2.5
        assert tool.speed(f"{here}/plain", size, probe) > 0 == tool.speed(f"{here}/plain", size, probe, 4)
        assert tool.speed(f"{here}/cut", size, probe) == 0
    finally:
        server.shutdown()
        server.server_close()


def test_updating_the_built_in_copy(tool, world, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(tool, "_Https", tool.urllib.request.HTTPRedirectHandler)
    mine, there = tmp_path / "lines.json", world.hub.folder / "lines.json"
    run = lambda *more: (monkeypatch.setattr("sys.argv", ["lines.py", "--from", f"{world.hub.here}/lines.json", str(mine), *more]), tool.main())[1]
    assert run() == 0 and not mine.exists()  # 取不到，不挡发版
    there.write_text(json.dumps({"schema": 1, "sources": [], "version": 3}), "utf-8")
    assert run() == 0 and json.loads(mine.read_text("utf-8"))["version"] == 3
    there.write_text(json.dumps({"schema": 1, "sources": [], "version": 4}), "utf-8")
    assert run("--check") == 1 and json.loads(mine.read_text("utf-8"))["version"] == 3
    there.write_text("<html>", "utf-8")
    assert run() == 0 and json.loads(mine.read_text("utf-8"))["version"] == 3
