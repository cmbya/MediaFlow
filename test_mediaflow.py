import tempfile, unittest, json, os
from unittest.mock import patch
from pathlib import Path
import httpx
from fastapi.testclient import TestClient
import app, resolve

url = "https://www.douyin.com/video/1234567890123456"
img = "https://cdn.douyinpic.com/a.jpg"
video = "https://cdn.douyinvod.com/a.mp4"


def parsed():
    return dict(
        uid="123",
        title="A/B",
        author="..",
        engine="fixture",
        assets=[dict(type="image", url=img, liveClipUrl=video)],
    )


def fake(addr, p, dest, jid, kind):
    f = dest.with_suffix(".mp4" if kind == "video" else ".jpg")
    f.write_bytes(b"data")
    return f.name


class Checks(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        app.DATA = Path(t.name) / "data"
        app.ROOT = Path(t.name) / "media"
        app.init()
        self.get = patch("app.resolve", side_effect=lambda u: parsed())
        self.get.start()
        self.addCleanup(self.get.stop)

    def test_text(self):
        self.assertEqual(
            resolve.links(
                "复制 " + url + " 你好 " + url + " https://v.kuaishou.com/ABC。"
            ),
            [url, "https://v.kuaishou.com/ABC"],
        )

    def test_redirect_domain(self):
        for u in [
            "https://douyin.com.example.com/a",
            "https://127.0.0.1",
            "https://douyin.com@127.0.0.1",
            "https://instagram.com:8000/",
        ]:
            self.assertRaises(ValueError, resolve.platform, u)

    def test_bad_file(self):
        self.assertRaises(ValueError, app.ext, b"<html>login</html>")

    def test_pages(self):
        obj = dict(aweme_id="123", images=[{"url_list": [img]}])
        self.assertEqual(
            resolve.dy_page("window._SSR_DATA = " + json.dumps(obj) + ";")["assets"][0][
                "url"
            ],
            img,
        )
        self.assertEqual(
            resolve.ks_page(
                "window.INIT_STATE="
                + json.dumps(dict(photoId="abc", mainMvUrls=[dict(url=video)]))
            )["assets"][0]["url"],
            video,
        )

    def test_download(self):
        with patch("app.fetch", side_effect=fake):
            self.assertEqual(app.enqueue([url, url]), [1, 1])
            app.work()
            files = app.listing()["jobs"][0]["files"]
            self.assertEqual(len(files), 2)
            self.assertTrue(all((app.ROOT / f).exists() for f in files))
            app.enqueue([url + "?other=1"])
            app.work()
            self.assertEqual(app.listing()["jobs"][0]["status"], "重复")

    def test_retry(self):
        app.enqueue([url])
        with (
            patch(
                "app.fetch",
                side_effect=[
                    httpx.ReadTimeout("offline"),
                    httpx.ReadTimeout("offline"),
                ],
            ),
            patch.object(app.STOP, "wait", return_value=False),
        ):
            app.work()
            self.assertEqual(app.listing()["jobs"][0]["status"], "失败")
            app.retry(1)
            self.assertEqual(app.listing()["jobs"][0]["status"], "等待")

    def test_partial(self):
        app.enqueue([url])

        def fail(*a):
            if a[-1] == "video":
                raise ValueError("missing")
            return fake(*a)

        with patch("app.fetch", side_effect=fail):
            app.work()
        self.assertFalse(list(app.ROOT.rglob("*.jpg")))
        self.assertEqual(app.listing()["jobs"][0]["status"], "失败")

    def test_restart(self):
        app.enqueue([url])
        app.sql("update jobs set status='下载中'")
        app.init()
        self.assertEqual(app.listing()["jobs"][0]["status"], "等待")

    def test_feed(self):
        with patch("app.discover", return_value=[url]):
            app.feed(dict(url="https://www.douyin.com/user/example"))
            app.check()
            app.checkfeed(1)
            app.check()
            self.assertEqual(len(app.listing()["jobs"]), 1)
            self.assertIn("新增 0", app.listing()["feeds"][0]["note"])

    def test_auth(self):
        with patch.dict(os.environ, MF_TOKEN="demo-admin", MF_SHORTCUT="demo-short"):
            c = TestClient(app.app)
            self.assertEqual(c.get("/api/list").status_code, 401)
            c.headers["authorization"] = "Bearer demo-short"
            self.assertEqual(c.get("/api/list").status_code, 401)
            self.assertEqual(
                c.post("/api/v1/parse-and-download", json={"url": url}).status_code, 200
            )
            c.headers["authorization"] = "Bearer demo-admin"
            self.assertEqual(c.get("/api/list").status_code, 200)

    def test_review(self):
        with (
            patch("resolve.primary", return_value={"error": "UPSTREAM_CHANGED"}),
            patch(
                "resolve.page",
                return_value='window.INIT_STATE={"x":{"result":226,"error_msg":"审核中"}}',
            ),
        ):
            self.assertRaisesRegex(
                ValueError,
                "审核",
                resolve.resolve,
                "https://www.kuaishou.com/short-video/abc",
            )

    def test_shortcut_get(self):
        with patch.dict(os.environ, MF_TOKEN="12345678", MF_SHORTCUT=""):
            client = TestClient(app.app)
            admin = {"Authorization": "Bearer 12345678"}
            self.assertEqual(client.get("/api/shortcut").status_code, 401)
            key = client.get("/api/shortcut", headers=admin).json()["key"]
            self.assertEqual(len(key), 32)
            app.init()
            self.assertEqual(app.shortcut_key(), key)
            path = "/api/mcp/save"
            for bad in ("", "wrong", "12345678"):
                self.assertEqual(
                    client.get(path, params={"key": bad, "url": url}).status_code, 401
                )
            self.assertEqual(client.get(path, params={"key": key}).status_code, 400)
            self.assertEqual(
                client.get(
                    path, params={"key": key, "url": "https://localhost/"}
                ).status_code,
                400,
            )
            self.assertFalse(app.listing()["jobs"])
            for i, link in enumerate(
                [
                    "https://v.douyin.com/ABC/",
                    "https://v.kuaishou.com/xyz",
                    "https://www.instagram.com/reel/abc/?a=1&b=c%2Bd",
                ],
                1,
            ):
                result = client.get(
                    path, params={"key": key, "url": "复制打开 " + link + " 看作品"}
                )
                self.assertEqual(result.json(), {"ok": True, "task_id": i, "ids": [i]})
                raw = client.get(f"{path}?key={key}&url={link}")
                self.assertEqual(raw.json(), result.json())
                self.assertEqual(app.listing()["jobs"][0]["url"], link)
            self.assertEqual(
                client.get(
                    "/api/list", headers={"Authorization": "Bearer " + key}
                ).status_code,
                401,
            )
            self.assertEqual(client.post("/api/shortcut/rotate").status_code, 401)
            new = client.post("/api/shortcut/rotate", headers=admin).json()["key"]
            self.assertNotEqual(new, key)
            self.assertEqual(
                client.get(path, params={"key": key, "url": url}).status_code, 401
            )
            self.assertEqual(
                client.get(path, params={"key": new, "url": url}).status_code, 200
            )

    def test_explicit_shortcut(self):
        with patch.dict(os.environ, MF_TOKEN="password", MF_SHORTCUT="custom-key"):
            c = TestClient(app.app)
            self.assertEqual(
                c.get(
                    "/api/mcp/save", params={"key": "custom-key", "url": url}
                ).status_code,
                200,
            )
            self.assertEqual(
                c.post(
                    "/api/shortcut/rotate", headers={"Authorization": "Bearer password"}
                ).status_code,
                409,
            )

    def test_platform_cookie_controls(self):
        store = app.login_store
        with patch.dict(
            os.environ, MF_TOKEN="test-password", MF_SHORTCUT="submit-only"
        ):
            c = TestClient(app.app)
            endpoint = "/api/settings/cookie"
            c.headers["authorization"] = "Bearer submit-only"
            self.assertEqual(c.post(endpoint, json={}).status_code, 401)
            c.headers["authorization"] = "Bearer test-password"
            for p, domain in store.SITES.items():
                value = "sessionid=private-test-value; id=abc=="
                r = c.post(
                    endpoint, json={"platform": p, "enabled": True, "value": value}
                )
                self.assertTrue(r.json()["enabled"])
                self.assertNotIn("private-test-value", store.file_for(p).read_text())
                self.assertNotIn("private-test-value", c.get("/api/settings").text)
                app.init()
                with httpx.Client(cookies=store.jar(p), trust_env=False) as http:
                    self.assertIn(
                        "private-test-value",
                        http.build_request("GET", "https://www." + domain).headers[
                            "cookie"
                        ],
                    )
                    self.assertNotIn(
                        "cookie",
                        http.build_request("GET", "https://cdn.example.org/").headers,
                    )
                self.assertEqual(
                    c.post(endpoint, json={"platform": p, "enabled": False}).json(),
                    dict(saved=True, enabled=False),
                )
                with store.export(p) as args:
                    self.assertEqual(args, [])
                c.post(endpoint, json={"platform": p, "enabled": True})
                with store.export(p) as args:
                    file = Path(args[1])
                    self.assertIn("private-test-value", file.read_text())
                    self.assertEqual(file.stat().st_mode & 0o777, 0o600)
                self.assertFalse(file.exists())
                c.post(endpoint, json={"platform": p, "clear": True})
                self.assertFalse(store.status(p)["saved"])

    def test_cookie_import_and_engine_priority(self):
        store = app.login_store
        old = app.DATA / "Instagram.txt"
        old.write_text(
            "# Netscape HTTP Cookie File\n#HttpOnly_.instagram.com\tTRUE\t/\tTRUE\t0\tsessionid\tstub\n.douyin.com\tTRUE\t/\tTRUE\t0\tother\tprivate"
        )
        app.init()
        self.assertNotIn("private", store.read("Instagram"))
        self.assertRaises(ValueError, store.update, "快手", True, old.read_text())
        with (
            patch(
                "resolve.primary",
                return_value=dict(
                    id="123", author={"name": "test"}, assets=parsed()["assets"]
                ),
            ),
            patch(
                "resolve.fallback",
                return_value=dict(
                    id="123", author={"name": "test"}, assets=parsed()["assets"]
                ),
            ),
        ):
            ig = "https://www.instagram.com/p/ABC/"
            self.assertEqual(resolve.resolve(ig)["engine"], "gallery-dl")
            self.assertEqual(resolve.resolve(url)["engine"], "ALLParse")
            store.update("Instagram", False, clear=True)
            app.init()
            self.assertEqual(resolve.resolve(ig)["engine"], "ALLParse")

    def test_storage_switch(self):
        new = app.ROOT.parent / "授权文件夹"
        new.mkdir()
        with (
            patch.dict(os.environ, TRIM_DATA_ACCESSIBLE_PATHS=str(new)),
            patch("app.fetch", side_effect=fake),
        ):
            app.enqueue([url])
            app.work()
            app.set_root({"path": str(new / "新作品")})
            app.init()
            self.assertEqual(app.media(1, 0).path.read_bytes(), b"data")
            self.get.stop()
            with patch("app.resolve", return_value={**parsed(), "uid": "different"}):
                app.enqueue([url + "?new"])
                app.work()
            self.assertTrue(app.media(2, 0).path.is_relative_to(new / "新作品"))
            self.assertEqual(app.listing()["root"], str(new / "新作品"))
            (new / "跳转").symlink_to(app.DATA)
            for bad in ["../data", str(app.DATA), str(new / "跳转"), "/etc", ""]:
                self.assertRaises(ValueError, app.set_root, {"path": bad})
            self.assertEqual(app.listing()["root"], str(new / "新作品"))

    def test_share_with_and_without_cookie(self):
        store = app.login_store
        client = httpx.Client
        for enabled in (False, True):
            store.update("Instagram", enabled, "sessionid=dummy")

            def redirect(request):
                self.assertEqual(
                    "sessionid=dummy" in request.headers.get("cookie", ""), enabled
                )
                return httpx.Response(
                    302, headers={"location": "/reel/ABC_12/?igsh=xyz"}
                )

            def factory(**kwargs):
                return client(transport=httpx.MockTransport(redirect), **kwargs)

            result = dict(
                id="ABC_12", author={"name": "test"}, assets=parsed()["assets"]
            )
            with (
                patch("resolve.httpx.Client", side_effect=factory),
                patch("resolve.primary", return_value=result) as primary,
                patch("resolve.fallback", return_value=result) as fallback,
            ):
                for kind in ("", "reel/", "p/"):
                    link = "https://www.instagram.com/share/" + kind + "example"
                    resolve.resolve(link)
                    (fallback if enabled else primary).assert_called_with(
                        "https://www.instagram.com/reel/ABC_12/", "Instagram"
                    )
                (primary if enabled else fallback).assert_not_called()

    def test_share_redirect_safety(self):
        client = httpx.Client
        for target, reason in (
            ("https://example.org/p/abc/", "非受信任"),
            ("/accounts/login/?next=xyz", "登录"),
            ("/share/again", "原帖地址"),
        ):

            def factory(**kwargs):
                return client(
                    transport=httpx.MockTransport(
                        lambda req: httpx.Response(302, headers={"location": target})
                    ),
                    **kwargs,
                )

            with patch("resolve.httpx.Client", side_effect=factory):
                self.assertRaisesRegex(
                    ValueError,
                    reason,
                    resolve.instagram_link,
                    "https://www.instagram.com/share/example",
                )

    def test_gallery_login_error(self):
        with patch(
            "resolve.child",
            return_value=[[-1, {"error": "HttpError", "message": "401 Unauthorized"}]],
        ):
            self.assertRaisesRegex(
                ValueError,
                "sessionid",
                resolve.gallery,
                "https://www.instagram.com/p/demo/",
            )
        for cookie, expected in [("csrftoken=fake", False), ("sessionid=test", True)]:
            app.login_store.update("Instagram", True, cookie)
            self.assertEqual(
                app.preferences()["cookies"]["Instagram"]["session_present"], expected
            )
