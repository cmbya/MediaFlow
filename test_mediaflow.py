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
                self.assertEqual(client.get(path, params={"key":bad, "url":url}).status_code, 401)
            self.assertEqual(client.get(path, params={"key":key}).status_code, 400)
            self.assertEqual(client.get(path, params={"key":key,"url":"https://localhost/"}).status_code, 400)
            self.assertFalse(app.listing()["jobs"])
            for i, link in enumerate(["https://v.douyin.com/ABC/", "https://v.kuaishou.com/xyz",
                                      "https://www.instagram.com/reel/abc/?a=1&b=c%2Bd"], 1):
                result = client.get(path, params={"key":key, "url":"复制打开 "+link+" 看作品"})
                self.assertEqual(result.json(), {"ok":True, "task_id":i, "ids":[i]})
                raw = client.get(f"{path}?key={key}&url={link}")
                self.assertEqual(raw.json(), result.json())
                self.assertEqual(app.listing()["jobs"][0]["url"], link)
            self.assertEqual(client.get("/api/list",headers={"Authorization":"Bearer "+key}).status_code,401)
            self.assertEqual(client.post("/api/shortcut/rotate").status_code,401)
            new = client.post("/api/shortcut/rotate", headers=admin).json()["key"]
            self.assertNotEqual(new, key)
            self.assertEqual(client.get(path, params={"key":key,"url":url}).status_code,401)
            self.assertEqual(client.get(path, params={"key":new,"url":url}).status_code,200)

    def test_explicit_shortcut(self):
        with patch.dict(os.environ, MF_TOKEN="password", MF_SHORTCUT="custom-key"):
            c = TestClient(app.app)
            self.assertEqual(c.get("/api/mcp/save",params={"key":"custom-key","url":url}).status_code,200)
            self.assertEqual(c.post("/api/shortcut/rotate", headers={"Authorization":"Bearer password"}).status_code,409)
