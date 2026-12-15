import sys, os

if __name__ == "__main__" and sys.argv[1:2] == ["--gallery_dl"]:
    sys.argv.pop(1)
    import gallery_dl

    sys.exit(gallery_dl.main())
if __name__ == "__main__" and sys.argv[1:2] == ["--yt_dlp"]:
    sys.argv.pop(1)
    import yt_dlp

    yt_dlp.main()
    sys.exit()
import sqlite3, json, time, secrets, threading, re, datetime, hashlib, shutil
from contextlib import contextmanager, asynccontextmanager
from pathlib import Path
from urllib.parse import urljoin
import httpx, uvicorn
import tempfile
import login_store
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from resolve import (
    BASE,
    platform,
    allowed,
    DOMAINS,
    CDN,
    UA,
    proxy,
    links,
    resolve,
    profile,
    discover,
)

DATA = Path(os.environ.get("MF_DATA", "data")).resolve()
ROOT = Path(os.environ.get("MF_MEDIA", "downloads")).resolve()
STOP = threading.Event()
MEDIA_KEY = secrets.token_urlsafe(32)


@contextmanager
def db():
    con = sqlite3.connect(DATA / "tasks.db", timeout=15)
    con.row_factory = sqlite3.Row
    try:
        with con:
            yield con
    finally:
        con.close()


def sql(q, *args):
    with db() as c:
        return [dict(r) for r in c.execute(q, args)]


def shortcut_key():
    key = os.getenv("MF_SHORTCUT") or (DATA / "shortcut.key").read_text().strip()
    if not key or key == os.getenv("MF_TOKEN"):
        return ""
    return key


def init():
    DATA.mkdir(exist_ok=True, parents=True)
    ROOT.mkdir(exist_ok=True, parents=True)
    login_store.init(DATA)
    keyfile = DATA / "shortcut.key"
    if not keyfile.exists():
        with keyfile.open("x") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(secrets.token_hex(16))
    with db() as c:
        c.executescript("""pragma journal_mode=WAL;
        create table if not exists jobs(id integer primary key,url text unique,p text,status text,title text default '',author text default '',engine text default '',uid text,files text default '[]',note text default '',created integer,unique(p,uid));
        create table if not exists feeds(id integer primary key,url text unique,p text,hours integer,due integer,note text default '等待首次检查');
        create table if not exists settings(name text primary key, value text not null);
        update jobs set status='等待' where status in ('解析中','下载中');
        """)
        if "storage" not in {
            row["name"] for row in c.execute("pragma table_info(jobs)")
        }:
            c.execute("alter table jobs add column storage text")
            c.execute("update jobs set storage=? where status='完成'", (str(ROOT),))


def roots():
    paths = [ROOT]
    for raw in os.getenv("TRIM_DATA_ACCESSIBLE_PATHS", "").split(":"):
        if raw.startswith("/") and Path(raw).is_dir():
            path = Path(raw).resolve()
            if path != Path("/") and path not in paths:
                paths.append(path)
    return paths


def checked_path(raw):
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
        raise ValueError("请输入有效的目录")
    path = Path(raw.strip())
    if ".." in path.parts:
        raise ValueError("目录不能包含上级跳转")
    path = (ROOT / path).resolve()
    if not any(path.is_relative_to(base) for base in roots()) or path.is_relative_to(
        DATA
    ):
        raise ValueError("目录未授权，请选择下方的可用目录或其子目录")
    return path


def current_root():
    saved = sql("select value from settings where name='root'")
    return saved[0]["value"] if saved else str(ROOT)


def enqueue(urls):
    ids = []
    with db() as c:
        for u in urls:
            c.execute(
                "insert or ignore into jobs(url,p,status,created) values(?,?,'等待',?)",
                (u, platform(u), int(time.time())),
            )
            ids.append(c.execute("select id from jobs where url=?", (u,)).fetchone()[0])
    return ids


def clean(x):
    return re.sub(r"[^\w .()-]", "_", str(x))[:48].strip(". ") or "未命名"


def ext(b):
    if len(b) >= 12 and b[4:8] == b"ftyp":
        return {b"avif": "avif", b"heic": "heic", b"qt  ": "mov"}.get(b[8:12], "mp4")
    if b.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if b.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if b.startswith(b"GIF8"):
        return "gif"
    if b[8:12] == b"WEBP":
        return "webp"
    raise ValueError("响应不是支持的图片或视频")


def fetch(url, p, dest, jid, kind):
    url = re.sub("^http:", "https:", url)
    with httpx.Client(
        proxy=proxy(p),
        cookies=login_store.jar(p),
        trust_env=False,
        timeout=30,
        headers={"User-Agent": UA, "Referer": "https://www." + DOMAINS[p][0] + "/"},
    ) as c:
        for _ in range(5):
            if not allowed(url, CDN + DOMAINS[p]):
                raise ValueError("媒体域名未获许可")
            with c.stream("GET", url) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["location"])
                    continue
                r.raise_for_status()
                size = 0
                with dest.open("wb") as f:
                    for block in r.iter_bytes(256 * 1024):
                        if not size:
                            suffix = ext(block)
                            if (kind == "video") != (suffix in ("mov", "mp4")):
                                raise ValueError("媒体类型不符")
                        size += len(block)
                        if size > 4 * 1024**3:
                            raise ValueError("单文件超过 4 GiB")
                        if STOP.is_set():
                            raise InterruptedError()
                        f.write(block)
                if size < 16:
                    raise ValueError("空文件")
                file = dest.with_suffix("." + suffix)
                dest.rename(file)
                return file.name
    raise ValueError("跳转过多")


def save(j, x):
    base = checked_path(j["storage"])
    root = base / j["p"] / clean(x["author"]) / datetime.date.today().isoformat()
    name = (
        clean(x["title"])[:32]
        + "_"
        + hashlib.sha256(x["uid"].encode()).hexdigest()[:16]
    )
    folder = root / name
    if not folder.resolve().is_relative_to(base):
        raise ValueError("非法存储目录")
    if folder.exists():
        raise ValueError("目标目录已存在，请检查媒体库")
    root.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".partial-", dir=root))
    names = []
    try:
        for i, a in enumerate(x["assets"], 1):
            sql(
                "update jobs set note=? where id=?",
                f"{i} / {len(x['assets'])}",
                j["id"],
            )
            for addr in [a["url"]] + (a.get("backups") or []):
                try:
                    names.append(
                        fetch(addr, j["p"], tmp / f"{i:03}.part", j["id"], a["type"])
                    )
                    break
                except (ValueError, httpx.HTTPError) as e:
                    last = e
            else:
                raise last
            if a.get("liveClipUrl"):
                names.append(
                    fetch(
                        a["liveClipUrl"], j["p"], tmp / f"{i:03}.part", j["id"], "video"
                    )
                )
        tmp.rename(folder)
        return [str((folder / f).relative_to(base)) for f in names]
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)


def safe_error(e):
    if type(e) == ValueError:
        return str(e)[:180]
    if isinstance(e, httpx.HTTPStatusError):
        return "远端 HTTP " + str(e.response.status_code)
    if isinstance(e, OSError) and e.errno == 28:
        return "磁盘空间不足"
    return type(e).__name__


def work():
    rows = sql("select * from jobs where status='等待' order by id limit 1")
    if not rows:
        return False
    j = rows[0]
    i = j["id"]
    j["storage"] = current_root()
    sql("update jobs set status='解析中',note='' where id=?", i)
    try:
        for attempt in range(2):
            x = resolve(j["url"])
            sql(
                "update jobs set status='下载中',engine=?,title=?,author=?,uid=? where id=?",
                x["engine"],
                x["title"],
                x["author"],
                x["uid"],
                i,
            )
            try:
                files = save(j, x)
                break
            except httpx.HTTPError:
                if attempt or STOP.wait(2):
                    raise
        sql(
            "update jobs set status='完成',files=?,storage=?,note='' where id=?",
            json.dumps(files, ensure_ascii=False),
            j["storage"],
            i,
        )
        if bark := os.getenv("BARK_URL"):
            try:
                httpx.post(
                    bark.rstrip("/"),
                    json=dict(
                        title="MediaFlow 下载完成",
                        body=j["p"] + " · " + x["title"][:60],
                    ),
                    timeout=5,
                    trust_env=False,
                )
            except Exception:
                pass
    except sqlite3.IntegrityError:
        sql("update jobs set status='重复',note='同一作品已在任务列表' where id=?", i)
    except Exception as e:
        sql(
            "update jobs set status=?,note=? where id=?",
            "等待" if STOP.is_set() else "失败",
            safe_error(e),
            i,
        )
    return True


def check():
    for s in sql("select * from feeds where due<=?", time.time()):
        if STOP.is_set():
            break
        try:
            items = discover(s["url"])
            old = {
                i["url"]
                for i in sql(
                    "select url from jobs where url in ("
                    + ",".join("?" * len(items))
                    + ")",
                    *items,
                )
            }
            enqueue(items)
            note = f"发现 {len(items)} 条，新增 {len(items) - len(old)} 条链接"
        except Exception as e:
            note = safe_error(e)
        sql(
            "update feeds set due=?,note=? where id=?",
            int(time.time()) + s["hours"] * 3600,
            note,
            s["id"],
        )


def loop(fn, interval):
    while not STOP.is_set():
        try:
            if fn():
                continue
        except Exception as e:
            print("调度异常", type(e).__name__, flush=True)
        STOP.wait(interval)


@asynccontextmanager
async def lifespan(app):
    init()
    STOP.clear()
    for f, n in [(work, 1), (check, 10)]:
        threading.Thread(target=loop, args=(f, n), daemon=True).start()
    yield
    STOP.set()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def protect(req: Request, next):
    path = req.url.path
    if path == "/api/mcp/save":
        keys = req.query_params.getlist("key")
        expected = shortcut_key()
        if (
            not expected
            or len(keys) != 1
            or not secrets.compare_digest(keys[0].encode(), expected.encode())
        ):
            return JSONResponse(
                {"detail": "快捷指令 Key 无效"},
                401,
                headers={"Cache-Control": "no-store"},
            )
    elif path not in ("/", "/vue.js", "/ui.js", "/style.css", "/health"):
        auth = req.headers.get("authorization", "")
        token = os.getenv("MF_TOKEN", "")
        short = shortcut_key() if path == "/api/v1/parse-and-download" else ""
        if not (
            token
            and secrets.compare_digest(auth.encode(), ("Bearer " + token).encode())
            or path.startswith("/api/file/")
            and secrets.compare_digest(
                req.cookies.get("mf_play", "").encode(), MEDIA_KEY.encode()
            )
            or short
            and path == "/api/v1/parse-and-download"
            and secrets.compare_digest(auth.encode(), ("Bearer " + short).encode())
        ):
            return JSONResponse({"detail": "访问密钥无效"}, 401)
    res = await next(req)
    if path == "/api/list":
        res.set_cookie(
            "mf_play",
            MEDIA_KEY,
            max_age=300,
            path="/api/file/",
            httponly=True,
            samesite="strict",
            secure=req.url.scheme == "https",
        )
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Cache-Control"] = "no-store"
    res.headers["Referrer-Policy"] = "no-referrer"
    return res


@app.exception_handler(ValueError)
async def err(req, e):
    return JSONResponse({"detail": safe_error(e)}, 400)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/")
def home():
    return FileResponse(BASE / "web/index.html")


@app.get("/api/list")
def listing():
    rows = sql("select * from jobs order by id desc")
    for r in rows:
        r["files"] = json.loads(r["files"])
    return dict(
        jobs=rows,
        feeds=sql("select * from feeds order by id desc"),
        root=current_root(),
    )


@app.get("/api/settings")
def preferences():
    return dict(
        root=current_root(),
        roots=[str(p) for p in roots()],
        cookies={p: login_store.public_status(p) for p in login_store.SITES},
    )


@app.post("/api/settings/cookie")
def set_login(body: dict):
    p = body.get("platform")
    if not isinstance(p, str) or p not in login_store.SITES:
        raise ValueError("未知平台")
    login_store.update(
        p, body.get("enabled"), body.get("value", ""), body.get("clear") is True
    )
    return login_store.public_status(p)


@app.post("/api/settings/root")
def set_root(body: dict):
    try:
        dest = checked_path(body.get("path"))
        dest.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=dest) as f:
            f.write(b"ok")
            f.flush()
    except (RuntimeError, OSError):
        raise ValueError("目录无法创建或写入，请检查目录权限和挂载") from None
    sql("insert or replace into settings(name,value) values('root',?)", str(dest))
    return dict(root=str(dest))


@app.get("/api/shortcut")
def shortcut_info():
    key = shortcut_key()
    if not key:
        raise HTTPException(409, "请将 MF_SHORTCUT 与登录密码设为不同的值")
    return {"key": key, "managed": not bool(os.getenv("MF_SHORTCUT"))}


@app.post("/api/shortcut/rotate")
def rotate_shortcut():
    if os.getenv("MF_SHORTCUT"):
        raise HTTPException(409, "请修改 MF_SHORTCUT 后重启")
    tmp = DATA / ("shortcut-" + secrets.token_hex(12))
    with tmp.open("x") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(secrets.token_hex(16))
    tmp.replace(DATA / "shortcut.key")
    return shortcut_info()


@app.get("/api/mcp/save")
def save_shortcut(request: Request):
    # Also accept a raw share link with its own & parameters after key=...&url=.
    raw = request.scope["query_string"].decode("utf-8", "replace")
    if re.match(r"^key=[^&]*&url=https?://", raw):
        text = raw.split("&url=", 1)[1]
    else:
        text = request.query_params.get("url", "")
    ids = enqueue(links(text))
    return {"ok": True, "task_id": ids[0], "ids": ids}


@app.post("/api/v1/parse-and-download")
def add(body: dict):
    return {"ids": enqueue(links(str(body.get("url", ""))))}


@app.post("/api/preview")
def preview(body: dict):
    x = resolve(links(str(body.get("url", "")))[0])
    return dict(
        title=x["title"],
        author=x["author"],
        engine=x["engine"],
        types=[a["type"] for a in x["assets"]],
    )


@app.post("/api/retry/{i}")
def retry(i: int):
    sql(
        "update jobs set status='等待',note='' where id=? and status in ('失败','暂停')",
        i,
    )


@app.post("/api/pause/{i}")
def pause(i: int):
    sql("update jobs set status='暂停' where id=? and status='等待'", i)


@app.post("/api/feed")
def feed(body: dict):
    u = links(str(body.get("url", "")))[0]
    sql(
        "insert or ignore into feeds(url,p,hours,due) values(?,?,?,0)",
        u,
        profile(u),
        max(1, min(720, int(body.get("hours", 12)))),
    )


@app.post("/api/check/{i}")
def checkfeed(i: int):
    sql("update feeds set due=0 where id=?", i)


@app.delete("/api/feed/{i}")
def remove(i: int):
    sql("delete from feeds where id=?", i)


@app.get("/api/file/{i}/{n}")
def media(i: int, n: int):
    row = sql("select files,storage from jobs where id=? and status='完成'", i)
    files = json.loads(row[0]["files"]) if row else []
    if not 0 <= n < len(files):
        raise HTTPException(404)
    base = checked_path(row[0]["storage"] or str(ROOT))
    f = (base / files[n]).resolve()
    if not f.is_relative_to(base) or not f.is_file():
        raise HTTPException(404)
    return FileResponse(f)


@app.get("/{filename}")
def static(filename: str):
    if filename not in ["vue.js", "style.css", "ui.js"]:
        raise HTTPException(404)
    return FileResponse(BASE / "web" / filename)


if __name__ == "__main__":
    if len(os.getenv("MF_TOKEN", "")) < 8:
        sys.exit("MF_TOKEN 至少 8 位")
    uvicorn.run(
        app,
        host=os.getenv("MF_HOST", "0.0.0.0"),
        port=int(os.getenv("MF_PORT", "18086")),
        access_log=False,
    )
