"""Sofi's Russian card, its relative links and missing documents."""
from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application

from scena_web.domain_redirect import with_legacy_redirects


class SofiRoutes(AsyncHTTPTestCase):
    def get_app(self):
        return with_legacy_redirects(Application())

    def read(self, path, method="GET"):
        return self.fetch(path, headers={"Host": "sofileroux.scena.life"},
                          method=method, follow_redirects=False)

    def test_russian_alias_uses_the_card_root_in_one_hop(self):
        for method in ("GET", "HEAD"):
            for path in ("/ru", "/ru/"):
                with self.subTest(method=method, path=path):
                    result = self.read(path + "?utm_source=a%20b&ref=1", method)
                    self.assertEqual(result.code, 308)
                    self.assertEqual(result.headers["Location"], "/?utm_source=a%20b&ref=1")
                    self.assertIn("noindex", result.headers["X-Robots-Tag"])
                    card = self.read(result.headers["Location"], method)
                    self.assertEqual(card.code, 200)
                    self.assertNotIn("Location", card.headers)
                    if method == "GET":
                        self.assertIn('<html lang="ru">', card.body.decode())
                        self.assertIn("София Леру", card.body.decode())
                    else:
                        self.assertEqual((result.body, card.body), (b"", b""))

    def test_relative_assets_and_scene(self):
        card = self.read("/")
        self.assertIn(b'href="scene.html"', card.body)
        self.assertIn(b'src="sofi-portrait.jpg"', card.body)
        for path, mime in (("/", "text/html"), ("/scene.html", "text/html"),
                           ("/sofi-portrait.jpg", "image/jpeg")):
            with self.subTest(path=path):
                result = self.read(path)
                self.assertEqual(result.code, 200)
                self.assertTrue(result.headers["Content-Type"].startswith(mime))
                self.assertIn("noindex", result.headers["X-Robots-Tag"])
                self.assertIn("Content-Security-Policy", result.headers)
                self.assertNotIn("Set-Cookie", result.headers)

    def test_missing_documents_stay_on_sofi(self):
        for method in ("GET", "HEAD"):
            for path in ("/absent.html", "/ru/absent", "/ro/", "/en/", "/missing.jpg"):
                with self.subTest(path=path, method=method):
                    result = self.read(path, method)
                    self.assertEqual(result.code, 404)
                    self.assertNotIn("Location", result.headers)
                    self.assertIn("noindex", result.headers["X-Robots-Tag"])
                    self.assertEqual(result.body, b"" if method == "HEAD" else b"Not found")
