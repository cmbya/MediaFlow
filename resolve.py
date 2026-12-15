"""Public posts and author discovery. No external aggregation service."""

import json, os, re, sys, subprocess, html
from pathlib import Path
from urllib.parse import urlparse, unquote, urljoin
import httpx
import login_store

BASE = (
    Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
)
DOMAINS = {
    "抖音": ("douyin.com", "iesdouyin.com"),
    "快手": ("kuaishou.com", "gifshow.com", "chenzhongtech.com"),
    "Instagram": ("instagram.com", "instagr.am"),
}
CDN = (
    "douyinvod.com",
    "douyinpic.com",
    "douyinstatic.com",
    "byteimg.com",
    "bytedance.com",
    "bytecdn.cn",
    "pstatp.com",
    "snssdk.com",
    "zjcdn.com",
    "toutiaoimg.com",
    "amemv.com",
    "ixigua.com",
    "bytegoofy.com",
    "kwaicdn.com",
    "kwimgs.com",
    "yximgs.com",
    "gifshow.com",
    "ksapisrv.com",
    "ks-cdn.com",
    "kuaishouzt.com",
    "kwai.net",
    "ksyuncdn.com",
    "cdninstagram.com",
    "fbcdn.net",
    "instagram.com",
)
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1"


def allowed(url, domains):
    p = urlparse(url)
    return (
        p.scheme == "https"
        and not p.username
        and not p.password
        and p.port in (443, None)
        and any(
            p.hostname == d or (p.hostname or "").endswith("." + d) for d in domains
        )
        and "\\" not in url
    )


def platform(url):
    for k, v in DOMAINS.items():
        if allowed(url, v):
            return k
    raise ValueError("只接受抖音、快手或 Instagram 的 HTTPS 分享链接")


def links(text):
    out = []
    for u in re.findall(r"https?://[a-zA-Z0-9._~:/?#@!$&()*+,=%-]+", text):
        u = re.sub("^http:", "https:", u.rstrip(".,!)")).split("#")[0]
        try:
            platform(u)
        except ValueError:
            continue
        if u not in out:
            out.append(u)
    if not out or len(out) > 30:
        raise ValueError("请提供 1 至 30 条有效分享链接")
    return out


def proxy(p):
    return (
        (os.getenv("PROXY_INSTAGRAM") if p == "Instagram" else None)
        or os.getenv("MF_PROXY_ALL")
        or None
    )


def page(url, p):
    with httpx.Client(
        proxy=proxy(p),
        cookies=login_store.jar(p),
        trust_env=False,
        timeout=12,
        headers={"User-Agent": UA},
    ) as c:
        for _ in range(5):
            if not allowed(url, DOMAINS[p]):
                raise ValueError("跨站跳转已停止")
            with c.stream("GET", url) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["location"])
                    continue
                r.raise_for_status()
                raw = bytearray()
                for block in r.iter_bytes():
                    raw.extend(block)
                    if len(raw) > 9000000:
                        raise ValueError("页面过大")
                return raw.decode(errors="replace")
    raise ValueError("跳转过多")


def walk(data):
    if isinstance(data, dict):
        yield data
        for v in data.values():
            yield from walk(v)
    elif isinstance(data, list):
        for v in data:
            yield from walk(v)


def dy_page(doc):
    for m in re.finditer(
        r"(?:_ROUTER_DATA|_SSR_DATA|_RENDER_DATA|__INIT_PROPS__|SSR_HYDRATED_DATA)\s*=\s*",
        doc,
    ):
        try:
            obj = json.JSONDecoder().raw_decode(doc[m.end() :])[0]
            if isinstance(obj, str):
                obj = json.loads(unquote(obj))
        except ValueError:
            continue
        for item in walk(obj):
            if not item.get("aweme_id"):
                continue

            def first(v):
                return ((v or {}).get("url_list") or [""])[0]

            assets = []
            for im in item.get("images") or []:
                assets.append(
                    dict(
                        type="image",
                        url=first(im),
                        liveClipUrl=first((im.get("video") or {}).get("play_addr")),
                    )
                )
            if not assets and (
                video := first((item.get("video") or {}).get("play_addr"))
            ):
                assets.append(dict(type="video", url=video))
            if assets:
                return dict(
                    id=item["aweme_id"],
                    author={"name": (item.get("author") or {}).get("nickname")},
                    title=item.get("desc"),
                    assets=assets,
                )
    raise ValueError("页面无可用作品")


def child(cmd, args, url, p):
    frozen = getattr(sys, "frozen", False)
    runner = [sys.executable, "--" + cmd] if frozen else [sys.executable, "-m", cmd]
    if proxy(p):
        args += ["--proxy", proxy(p)]
    with login_store.export(p) as cookies:
        result = subprocess.run(
            runner + args + cookies + ["--", url], capture_output=True, timeout=50
        )
    if result.returncode:
        raise ValueError("检查网络或登录状态")
    return json.loads(result.stdout)


class InstagramError(ValueError):
    """Fixed messages only. Never include raw responses or login data."""


def ig_post(url):
    m = re.fullmatch(
        r"/(?:[A-Za-z0-9_.]+/)?(p|reels?|tv)/([A-Za-z0-9_-]+)/?", urlparse(url).path
    )
    if m and not urlparse(url).path.startswith("/share/"):
        kind = "reel" if m[1] == "reels" else m[1]
        return f"https://www.instagram.com/{kind}/{m[2]}/"


def instagram_link(url):
    path = urlparse(url).path
    if not re.fullmatch(r"/share/(?:p/|reels?/|tv/)?[A-Za-z0-9_-]+/?", path):
        if direct := ig_post(url):
            return direct
        raise ValueError("请使用 Instagram 帖子、Reel 或分享链接")
    # Resolve only on Instagram. Stop before requesting the post itself.
    sites = (
        "www.instagram.com",
        "instagram.com",
        "m.instagram.com",
        "instagr.am",
        "www.instagr.am",
    )
    headers = {
        "User-Agent": UA,
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "same-origin",
    }
    try:
        with httpx.Client(
            trust_env=False,
            proxy=proxy("Instagram"),
            cookies=login_store.jar("Instagram"),
            headers=headers,
            timeout=12,
            follow_redirects=False,
        ) as c:
            for _ in range(5):
                if (
                    not allowed(url, DOMAINS["Instagram"])
                    or urlparse(url).hostname not in sites
                ):
                    raise ValueError("Instagram 分享地址跳转到了非受信任站点")
                if direct := ig_post(url):
                    return direct
                if urlparse(url).path.startswith(
                    ("/accounts/", "/challenge/", "/checkpoint/")
                ):
                    raise ValueError(
                        "Instagram 要求登录或验证，请在网页确认能打开原帖后更新 Cookie"
                    )
                with c.stream("GET", url) as r:
                    if r.is_redirect and r.headers.get("location"):
                        url = urljoin(url, r.headers["location"])
                        continue
                    if r.status_code == 429:
                        raise ValueError("Instagram 请求过于频繁，请稍后重试")
                    if r.status_code in (401, 403):
                        raise ValueError(
                            "Instagram 拒绝访问分享链接，请检查登录状态和访问权限"
                        )
                    if r.status_code == 404:
                        raise ValueError("Instagram 分享链接不可用，请重新复制原帖地址")
                    if r.status_code >= 400:
                        raise ValueError(f"Instagram 分享链接返回 HTTP {r.status_code}")
                    break
    except httpx.HTTPError as exc:
        raise ValueError(
            "无法连接 Instagram 分享页，请检查 NAS 网络和 Instagram 代理"
        ) from exc
    raise ValueError(
        "Instagram 未返回原帖地址，请在浏览器打开分享链接并复制跳转后的 /p/ 或 /reel/ 地址"
    )


def gallery(url, profile=False):
    result = child(
        "gallery_dl",
        ["--config-ignore", "-j"] + (["--post-range", "1-12"] if profile else []),
        url,
        "Instagram",
    )
    rows = [row for row in result if row[0] == 3]
    if rows:
        return rows
    # gallery-dl -j may return exit code 0 alongside an error event.
    for row in result:
        if row[0] != -1 or not isinstance(row[1], dict):
            continue
        msg = str(row[1]).lower()
        if "429" in msg or "ratelimit" in msg:
            raise InstagramError("Instagram 限流，请稍后重试")
        if "401" in msg or "login" in msg or "authenticat" in msg:
            raise InstagramError(
                "Instagram 未接受当前登录状态，请在已登录的 Instagram 页面重新导出含 sessionid 的 Cookie"
            )
        if "403" in msg or "authorization" in msg:
            raise InstagramError("Instagram 拒绝访问，请确认当前账号能查看原帖")
    raise InstagramError("Instagram 未返回媒体，请确认原帖仍可访问")


def fallback(url, p):
    if p == "快手":
        m = re.search(r"/(?:short-video|fw/photo)/([a-zA-Z0-9_-]+)", urlparse(url).path)
        if login_store.active(p):
            try:
                return ks_page(page(url, p))
            except (ValueError, IndexError, StopIteration, httpx.HTTPError):
                if not m:
                    raise
        if m:
            url = "https://v.m.chenzhongtech.com/fw/photo/" + m[1]
        return ks_page(page(url, p))
    if p == "抖音":
        return dy_page(page(url, p))
    if not re.match(r"^/(?:p|reels?|tv)/[A-Za-z0-9_-]+/?$", urlparse(url).path):
        raise ValueError("请输入 Instagram 作品链接")
    rows = gallery(url)
    info = rows[0][2]
    return dict(
        id=info.get("post_shortcode") or info.get("shortcode") or info["post_id"],
        title=info.get("description"),
        author={"name": info.get("username")},
        assets=[
            dict(type="video" if r[2].get("extension") == "mp4" else "image", url=r[1])
            for r in rows
        ],
    )


def ytdlp(url, p):
    if p == "Instagram" and not re.match(
        r"^/(?:p|reels?|tv)/[A-Za-z0-9_-]+/?$", urlparse(url).path
    ):
        raise ValueError("请输入 Instagram 作品链接")
    x = child(
        "yt_dlp",
        ["--ignore-config", "--no-playlist", "-J", "-f", "best[ext=mp4]/best"],
        url,
        p,
    )
    return dict(
        id=x["id"],
        title=x.get("title"),
        author={"name": x.get("uploader")},
        assets=[dict(type="video", url=i["url"]) for i in x.get("entries", [x])],
    )


def primary(url, p):
    e = BASE / "engine"
    env = dict(os.environ, MF_PROXY=proxy(p) or "")
    result = subprocess.run(
        [e / "bun", e / "parse.js"],
        input=url.encode(),
        capture_output=True,
        env=env,
        timeout=24,
    )
    if not result.stdout:
        raise ValueError("引擎启动失败")
    return json.loads(result.stdout.splitlines()[-1])


def resolve(url):
    p = platform(url)
    if p == "Instagram":
        url = instagram_link(url)
    engines = [("ALLParse", primary)]
    engines.append(("gallery-dl" if p == "Instagram" else p + "页面", fallback))
    if p != "快手":
        engines.append(("yt-dlp", ytdlp))
    if login_store.active(p):
        # Prefer the authenticated path. ALLParse stays anonymous.
        engines.append(engines.pop(0))
    errors = []
    for name, fn in engines:
        try:
            x = fn(url, p)
            if "error" in x:
                errors.append(name + " " + str(x["error"])[:45])
                continue
            if (
                not x.get("id")
                or not x["assets"]
                or not all(a.get("url") for a in x["assets"])
            ):
                raise ValueError()
            return dict(
                title=(x.get("title") or str(x["id"]))[:200],
                author=(x.get("author") or {}).get("name") or "未知作者",
                uid=str(x["id"]),
                assets=x["assets"],
                engine=name,
            )
        except Exception as exc:
            if isinstance(exc, ReviewPending):
                raise ValueError(str(exc)) from exc
            if isinstance(exc, InstagramError):
                errors.append(name + " " + str(exc))
            else:
                errors.append(name + " " + type(exc).__name__)
    raise ValueError("解析失败 · " + " / ".join(errors))


def profile(url):
    p = platform(url)
    path = urlparse(url).path.strip("/")
    patterns = {
        "抖音": r"user/[\w-]+",
        "快手": r"profile/[\w-]+",
        "Instagram": r"[a-zA-Z0-9_.]+",
    }
    if not re.fullmatch(patterns[p], path) or path in (
        "reel",
        "p",
        "explore",
        "stories",
    ):
        raise ValueError("请粘贴作者主页完整网址")
    return p


def discover(url):
    p = profile(url)
    if p == "Instagram":
        found = [
            "https://www.instagram.com/p/" + r[2]["post_shortcode"] + "/"
            for r in gallery(url, True)
            if r[2].get("post_shortcode")
        ]
    else:
        doc = (
            html.unescape(unquote(page(url, p)))
            .replace("\\u002F", "/")
            .replace("\\/", "/")
        )
        pattern, base = (
            ("/(?:video|note)/[0-9]{12,22}", "https://www.douyin.com")
            if p == "抖音"
            else ("/short-video/[a-zA-Z0-9_-]+", "https://www.kuaishou.com")
        )
        found = [base + s for s in re.findall(pattern, doc)]
    if not found:
        raise ValueError("未发现作品，可能需要登录或页面由脚本渲染")
    return list(dict.fromkeys(found))[:12]


class ReviewPending(Exception):
    pass


def ks_page(doc):
    raw = re.split(r"window\.INIT_STATE\s*=\s*", doc, 1)[1]
    data = json.JSONDecoder().raw_decode(raw)[0]
    if any(
        v.get("result") == 226 and "审核" in str(v.get("error_msg")) for v in walk(data)
    ):
        raise ReviewPending("快手显示作品正在审核，请稍后再试")
    item = next(
        x
        for x in walk(data)
        if x.get("photoId") and (x.get("mainMvUrls") or x.get("picUrls"))
    )
    assets = [dict(type="image", url=i["url"]) for i in item.get("picUrls") or []]
    if not assets:
        assets = [dict(type="video", url=item["mainMvUrls"][0]["url"])]
    return dict(
        id=item["photoId"],
        title=item.get("caption"),
        author={"name": item.get("userName")},
        assets=assets,
    )
