"""Per-platform login data. Only the admin write API accepts plaintext."""

import io
import os
import re
import tempfile
import threading
from contextlib import contextmanager
from http.cookiejar import MozillaCookieJar
from cryptography.fernet import Fernet, InvalidToken

SITES = {"Instagram": "instagram.com", "抖音": "douyin.com", "快手": "kuaishou.com"}
LOCK = threading.RLock()
_directory = None


def normalize(platform, raw):
    site = SITES[platform]
    if not isinstance(raw, str) or len(raw) > 512000:
        raise ValueError("Cookie 内容过大或格式不正确")
    raw = raw.lstrip("\ufeff").strip(" \r\n")
    lines = []
    if "\t" in raw or raw.startswith("#"):
        for line in raw.splitlines():
            line = line.removeprefix("#HttpOnly_")
            if not line.strip() or line.startswith("#"):
                continue
            fields = line.split("\t")
            if len(fields) != 7:
                raise ValueError("请导入 Netscape cookies.txt 文件")
            domain, subs, path, secure, expires, name, value = fields
            host = domain.lstrip(".").lower()
            if host != site and not host.endswith("." + site):
                continue
            if (
                not re.fullmatch(r"[a-z0-9.-]+", host)
                or not path.startswith("/")
                or subs not in ("TRUE", "FALSE")
            ):
                raise ValueError("Cookie 域名或路径格式不正确")
            if not expires:
                expires = "0"
            if not re.fullmatch(r"[0-9]{1,12}", expires):
                raise ValueError("Cookie 过期时间格式不正确")
            domain = ("." if subs == "TRUE" else "") + host
            lines.append((domain, subs, path, "TRUE", expires, name, value))
    else:
        raw = re.sub(r"^cookie:\s*", "", raw, flags=re.I)
        for pair in raw.split(";"):
            if not pair.strip():
                continue
            name, sep, value = pair.strip().partition("=")
            if not sep:
                raise ValueError("请粘贴 name=value; name2=value2 格式的 Cookie")
            lines.append(("." + site, "TRUE", "/", "TRUE", "0", name, value))
    if not lines:
        raise ValueError("未找到当前平台的 Cookie")
    for row in lines:
        if not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", row[5]) or any(
            not re.fullmatch(r"[ -~]*", v) for v in row
        ):
            raise ValueError("Cookie 含无效字符，请重新导出")
    return "# Netscape HTTP Cookie File\n" + "".join(
        "\t".join(row) + "\n" for row in lines
    )


class Jar(MozillaCookieJar):
    def load_text(self, text):
        # Netscape zero denotes a session cookie, not an expired cookie.
        lines = []
        for row in text.splitlines():
            fields = row.split("\t")
            if len(fields) == 7 and fields[4] == "0":
                fields[4] = ""
            lines.append("\t".join(fields))
        self._really_load(
            io.StringIO("\n".join(lines) + "\n"), "cookies.txt", True, False
        )
        if not len(self):
            raise ValueError("Cookie 已过期，请重新导入")
        return self


def init(directory):
    global _directory
    _directory = directory
    with LOCK:
        key = directory / "login.key"
        if not key.exists():
            write_private(key, Fernet.generate_key())
        for p in SITES:
            old = directory / (p + ".txt")
            if old.is_file() and not file_for(p).exists():
                try:
                    update(p, True, old.read_text())
                except (ValueError, OSError):
                    continue


def file_for(p):
    if p not in SITES:
        raise ValueError("未知平台")
    return _directory / (SITES[p] + ".login")


def write_private(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(content)
    os.replace(f.name, path)


def cipher():
    return Fernet((_directory / "login.key").read_bytes())


def status(p):
    with LOCK:
        path = file_for(p)
        state = path.read_bytes()[:1] if path.exists() else b""
        return {"saved": state in (b"0", b"1"), "enabled": state == b"1"}


def active(p):
    return _directory is not None and status(p)["enabled"]


def read(p):
    with LOCK:
        if not active(p):
            return ""
        try:
            return cipher().decrypt(file_for(p).read_bytes()[1:]).decode()
        except InvalidToken:
            raise ValueError("Cookie 无法解密，请重新保存") from None


def update(p, enabled, raw="", clear=False):
    with LOCK:
        path = file_for(p)
        if clear:
            # Tombstone prevents re-import of a legacy file at the next startup.
            write_private(path, b"-")
            return
        if type(enabled) is not bool:
            raise ValueError("请选择是否启用")
        if raw:
            text = normalize(p, raw)
            Jar().load_text(text)
            encrypted = cipher().encrypt(text.encode())
        elif status(p)["saved"]:
            encrypted = path.read_bytes()[1:]
        else:
            raise ValueError("请先填写 Cookie")
        write_private(path, (b"1" if enabled else b"0") + encrypted)


def jar(p):
    text = read(p)
    return Jar().load_text(text) if text else Jar()


@contextmanager
def export(p):
    text = read(p)
    if not text:
        yield []
        return
    Jar().load_text(text)
    with tempfile.TemporaryDirectory(prefix="mf-login-") as d:
        with tempfile.NamedTemporaryFile(dir=d, delete=False, suffix=".txt") as f:
            f.write(text.encode())
        yield ["--cookies", f.name]


def public_status(p):
    with LOCK:
        info = status(p)
        if p == "Instagram" and info["enabled"]:
            try:
                info["session_present"] = any(
                    c.name == "sessionid" and bool(c.value) for c in jar(p)
                )
            except ValueError:
                info["session_present"] = False
        return info
