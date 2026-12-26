"""清单：名字和版本号的写法、公钥、签名。不碰数据库和磁盘。"""

import base64
import binascii
import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.serialization import load_der_public_key

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,149}")
SHA256 = re.compile(r"[0-9a-f]{64}")
SUMS, PLAIN, SIGNED = "SHA256SUMS.txt", "version.json", "version.signed.json"
SMALL = 4 << 20  # 清单这类小文件最多多大
LARGE = 300 << 20  # 一个安装包最多多大
TINY = 64 << 10  # 没有签名的 version.json 最多多大
MOST = 40  # 一版最多几个文件


class Bad(Exception):
    """不能要：签名不对、内容和清单不一样。要马上告诉站长。"""


class Later(Exception):
    """这次没成，下次再试：连不上、文件还没传全。"""


@dataclass(frozen=True)
class Release:
    version: str
    manifest: bytes
    signed: bytes | None
    files: list[dict]  # [{name, size, sha256}]

    @property
    def size(self) -> int:
        return sum(f["size"] for f in self.files)


def name_ok(name: object) -> str:
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise Bad(f"名称无效：{str(name)[:60]!r}")
    return name


def loose_ok(path: str) -> str:
    """没有签名的只收配置这类文件，凭据漏了也放不出安装包。最多一层文件夹，文件夹名里没有点，不会和文件撞上。"""
    folder, _, name = path.rpartition("/")
    name_ok(name)
    if not name.lower().endswith((".json", ".txt")):
        raise Bad(f"未签名的渠道仅支持 .json 和 .txt：{name[:60]}")
    if (folder or "/" in path) and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,49}", folder):
        raise Bad("文件夹名称无效，最多支持一层")
    return path


def path_ok(path: str) -> str:
    """带文件夹的名字，每一段都照文件名查。"""
    for part in path.split("/"):
        name_ok(part)
    if len(path) > 200:
        raise Bad("名称过长")
    return path


def newer(a: str, b: str) -> bool:
    """a 比 b 新。0.10.0 比 0.9.0 新，1.0.0 比 1.0.0-beta.2 新，加号后面的不算。b 空着就算新。"""
    return not b or _order(a) > _order(b)


def _order(text: str) -> tuple:
    main, _, pre = text.removeprefix("v").split("+")[0].partition("-")
    part = lambda s: [(0, int(x), "") if x.isdecimal() else (1, 0, x) for x in s.split(".")]
    numbers = part(main)
    while len(numbers) > 1 and numbers[-1] == (0, 0, ""):  # 1.0 和 1.0.0 一样
        numbers.pop()
    return numbers, not pre, part(pre)


def clean_key(text: str) -> str:
    """认 PEM 或一行 base64，存成一行。只收 P-256 的公钥。"""
    body = "".join(line for line in text.strip().splitlines() if not line.startswith("-----"))
    try:
        der = base64.b64decode("".join(body.split()), validate=True)
        key = load_der_public_key(der)
    except ValueError as e:
        raise ValueError("公钥无效，请使用 P-256 公钥（PEM 或单行 base64）") from e
    if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != "secp256r1":
        raise ValueError("公钥必须是 P-256 类型")
    return base64.b64encode(der).decode()


def print_of(key: str) -> str:
    """公钥的指纹，给人核对用。"""
    seen = hashlib.sha256(base64.b64decode(key)).hexdigest()[:16]
    return " ".join(seen[i:i + 4] for i in range(0, 16, 4))


def _signed_by(data: bytes, signature: bytes, keys: list[str]) -> bool:
    if len(signature) != 64:
        return False
    der = encode_dss_signature(int.from_bytes(signature[:32]), int.from_bytes(signature[32:]))
    for key in keys:
        try:
            load_der_public_key(base64.b64decode(key)).verify(der, data, ec.ECDSA(hashes.SHA256()))
            return True
        except InvalidSignature:
            continue
    return False


def open_signed(signed: bytes, channel: str, keys: list[str]) -> Release:
    """验签名，再看清单。签名不对的一个字也不看。"""
    try:
        envelope = json.loads(signed)
        plain = base64.b64decode(envelope["payload"], validate=True)
        signature = base64.b64decode(envelope["signature"], validate=True)
    except (ValueError, KeyError, TypeError, RecursionError, binascii.Error) as e:
        raise Bad(f"{SIGNED} 格式错误") from e
    if not _signed_by(plain, signature, keys):
        raise Bad("清单签名无效")
    try:
        told = json.loads(plain)
        version, theirs = name_ok(told["version"]), told["channel"]
        files = _files([*told["files"].values()], LARGE, name_ok)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as e:
        raise Bad("清单缺少必要字段") from e
    if theirs != channel:
        raise Bad(f"这是 {str(theirs)[:40]} 渠道的清单，与当前渠道不符")
    if len(version) > 80:
        raise Bad("版本号过长")
    return Release(version, plain, signed, files)


def open_plain(plain: bytes, files: list[dict]) -> Release:
    """没有签名的 version.json，只看得出版本号，有哪些文件由推送的一方说。"""
    if len(plain) > TINY:
        raise Bad(f"{PLAIN} 过大，不能超过 64 KB")
    try:
        version = name_ok(json.loads(plain)["version"])
    except (ValueError, KeyError, TypeError, RecursionError) as e:
        raise Bad(f"{PLAIN} 中没有版本号") from e
    if len(version) > 80:
        raise Bad("版本号过长")
    return Release(version, plain, None, _files(files, SMALL, loose_ok))


def _files(files: list[dict], most: int, ok: Callable[[str], str]) -> list[dict]:
    out = [{"name": ok(f["name"]), "size": f["size"], "sha256": f["sha256"]} for f in files]
    names = [f["name"].lower() for f in out]
    if not out or len(out) > MOST or len({*names}) < len(names) or {SUMS.lower(), PLAIN, SIGNED} & {*names}:
        raise Bad("清单中的文件信息有误")
    for f in out:
        if type(f["size"]) is not int or not 0 < f["size"] <= most or not isinstance(f["sha256"], str) or not SHA256.fullmatch(f["sha256"]):
            raise Bad(f"{f['name']} 的大小或校验值有误")
    return out


def sums(files: list[dict]) -> bytes:
    return "".join(f"{f['sha256']}  {f['name']}\n" for f in files).encode()
