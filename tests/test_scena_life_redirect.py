"""Real local HTTP tests for host, method, path and query preservation."""
from pathlib import Path
import unittest
from urllib.parse import urlsplit
from xml.etree import ElementTree
from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application, RequestHandler
from scena_web.domain_redirect import with_legacy_redirects
from scena_web.newcard import newcard_routes


class ExistingHandler(RequestHandler):
    def get(self):
        self.write("existing handler")
    def head(self):
        self.get()
    def post(self):
        self.write("existing POST handler")


class DomainRedirectTests(AsyncHTTPTestCase):
    def get_app(self):
        return with_legacy_redirects(Application([*newcard_routes(), (r"/.*", ExistingHandler)]))

    def request(self, path, host="scenaonline.vercel.app", method="GET"):
        return self.fetch(path, method=method, body=b"test" if method == "POST" else None,
                          headers={"Host": host}, follow_redirects=False)

    def test_apex_public_reads_preserve_exact_path_and_query(self):
        cases = {
            '/': '/', '/?page=model&lang=ro': '/ro/model/',
            '/?page=scene&lang=ru': '/ru/',
            '/?page=professional&lang=en&utm_source=QR%20code': '/en/makeup/?utm_source=QR+code',
            '/?page=portfolio&lang=ru&view=model': '/ru/portfolio/model/',
            '/robots.txt': '/robots.txt', '/sitemap.xml': '/sitemap.xml', '/llms.txt': '/llms.txt',
            '/scena-assets/abc.webp?version=1': '/scena-assets/abc.webp?version=1',
            '/ro/model/': '/ro/model/',
            '/card': '/card', '/card/?utm_source=nfc': '/card/?utm_source=nfc',
            '/card/assets/portrait.webp': '/card/assets/portrait.webp',
        }
        for path, target in cases.items():
            with self.subTest(path=path, host='scena.life'):
                response = self.request(path, host='scena.life')
                platform_documents = {'/', '/robots.txt', '/sitemap.xml', '/llms.txt'}
                if path in platform_documents:
                    self.assertEqual(response.code, 200)
                    self.assertNotIn('Location', response.headers)
                    self.assertIn(b'scena.life', response.body)
                    continue
                if path == '/?page=scene&lang=ru':
                    self.assertEqual(response.code, 308)
                    self.assertEqual(response.headers['Location'], '/ru/?page=scene')
                    continue
                self.assertEqual(response.code, 308)
                self.assertEqual(response.headers['Location'], 'https://mbstudio.scena.life' + target)
                self.assertNotIn('X-Robots-Tag', response.headers)

    def test_apex_salon_head_redirects(self):
        response = self.request("/?page=model&lang=ro", host="scena.life", method="HEAD")
        self.assertEqual(response.code, 308)
        self.assertEqual(response.body, b"")
        self.assertEqual(response.headers["Location"], "https://mbstudio.scena.life/ro/model/")

    def test_old_platform_destinations_reach_200_in_one_hop(self):
        pages = {
            '/': '/', '/ro': '/', '/ro/': '/', '/ru': '/ru/', '/ru/': '/ru/',
            '/?page=scene&lang=ru': '/ru/', '/?lang=ro': '/',
            '/newcard/': '/newcard', '/podium/': '/podium', '/ru/podium': '/ru/podium',
            '/sitemap.xml': '/sitemap.xml', '/llms.txt': '/llms.txt',
        }
        for method in ('GET', 'HEAD'):
            for path, target in pages.items():
                with self.subTest(path=path, method=method):
                    old = self.request(path, method=method)
                    self.assertEqual(old.code, 308)
                    self.assertEqual(old.headers['Location'], 'https://scena.life' + target)
                    destination = urlsplit(old.headers['Location'])
                    final = self.request(destination.path, host=destination.hostname, method=method)
                    self.assertEqual(final.code, 200)
                    self.assertNotIn('Location', final.headers)
                    if method == 'HEAD':
                        self.assertEqual((old.body, final.body), (b'', b''))

    def test_legacy_robots_is_local_and_sitemap_has_only_live_platform_pages(self):
        robots = self.request('/robots.txt')
        self.assertEqual(robots.code, 200)
        self.assertNotIn('Location', robots.headers)
        self.assertIn('text/plain', robots.headers['Content-Type'])
        self.assertIn(b'Disallow: /api/', robots.body)
        self.assertIn(b'Sitemap: https://scena.life/sitemap.xml', robots.body)
        self.assertNotIn(b'mbstudio', robots.body)
        head = self.request('/robots.txt', method='HEAD')
        self.assertEqual((head.code, head.body), (200, b''))
        self.assertEqual(self.request('/sitemap.xml?lang=en&utm_source=test').headers['Location'],
                         'https://scena.life/sitemap.xml')
        dest = urlsplit(self.request('/sitemap.xml').headers['Location'])
        sitemap = self.request(dest.path, host=dest.hostname)
        self.assertEqual(sitemap.code, 200)
        self.assertIn('application/xml', sitemap.headers['Content-Type'])
        urls = ElementTree.fromstring(sitemap.body).findall('{*}url/{*}loc')
        self.assertTrue(urls)
        for loc in urls:
            url = urlsplit(loc.text)
            self.assertEqual((url.scheme, url.netloc), ('https', 'scena.life'))
            doc = self.request(url.path, host=url.hostname)
            self.assertEqual(doc.code, 200)
            self.assertIn(f'<link rel="canonical" href="{loc.text}">'.encode(), doc.body)
            self.assertNotIn('noindex', doc.headers['X-Robots-Tag'])

    def test_explicit_studio_links_stay_with_mb_studio(self):
        paths = {
            '/?page=posts&lang=ru&destination=professional': '/ru/publikatsii/professional/',
            '/?page=shop&lang=en': '/en/market/', '/?page=model&lang=ru': '/ru/model/',
            '/?page=booking&lang=ro': '/ro/programare/', '/ro/model/': '/ro/model/',
            '/ru/makiyazh/': '/ru/makiyazh/', '/en/market/': '/en/market/',
            '/card': '/card/', '/card/?utm_source=nfc': '/card/?utm_source=nfc',
            '/card/portrait.webp?v=1': '/card/portrait.webp?v=1',
            '/ru/?page=shop': '/ru/market/', '/scena-assets/abc.webp': '/scena-assets/abc.webp',
            '/?page=booking&service=trial&lang=ru&private=abc': '/ru/zapis/trial/',
        }
        for path, target in paths.items():
            for method in ('GET', 'HEAD'):
                with self.subTest(path=path, method=method):
                    r = self.request(path, method=method)
                    self.assertEqual(r.code, 308)
                    self.assertEqual(r.headers['Location'], 'https://mbstudio.scena.life' + target)
                    self.assertNotIn('Set-Cookie', r.headers)
                    if method == 'HEAD':
                        self.assertEqual(r.body, b'')

    def test_only_public_queries_may_move_between_hosts(self):
        for path in ('/?admin=1', '/?page=admin', '/?page=shop&page=scene',
                     '/?page=unknown', '/ru/unknown/', '/ru/?admin=1'):
            with self.subTest(path=path):
                r = self.request(path)
                self.assertEqual(r.code, 404)
                self.assertIn('noindex', r.headers['X-Robots-Tag'])
                self.assertNotIn('Location', r.headers)
        for path, expected in (
            ('/?lang=ru&utm_source=QR%20code&utm_source=B&private=example',
             'https://scena.life/ru/?utm_source=QR+code&utm_source=B'),
            ('/card/?private=example', 'https://mbstudio.scena.life/card/'),
            ('/ru/makiyazh/?utm_medium=web&private=example',
             'https://mbstudio.scena.life/ru/makiyazh/?utm_medium=web'),
        ):
            self.assertEqual(self.request(path).headers['Location'], expected)

    def test_google_and_browser_receive_the_same_responses(self):
        for path, expected in (('/', 308), ('/robots.txt', 200), ('/sitemap.xml', 308),
                               ('/?page=shop&lang=en', 308)):
            regular = self.request(path)
            robot = self.fetch(path, follow_redirects=False, headers={
                'Host': 'scenaonline.vercel.app',
                'User-Agent': 'Mozilla/5.0 (compatible; Google-InspectionTool/1.0)',
            })
            self.assertEqual(robot.code, expected)
            self.assertEqual(robot.code, regular.code)
            self.assertEqual(robot.headers.get('Location'), regular.headers.get('Location'))
            self.assertEqual(robot.body, regular.body)

    def test_only_exact_old_host_uses_the_alias_policy(self):
        r = self.fetch('/', headers={'Host': 'scenaonline.vercel.app:8080',
                                    'X-Forwarded-Host': 'mbstudio.scena.life'}, follow_redirects=False)
        self.assertEqual(r.headers['Location'], 'https://scena.life/')
        for host in ('makeup.scena.life', 'mbstudio.scena.life', 'scenaonline.vercel.app.example'):
            r = self.request('/ru/model/', host=host)
            self.assertEqual((r.code, r.body), (200, b'existing handler'))
        r = self.request('/', host='sofileroux.scena.life')
        self.assertEqual(r.code, 200)
        self.assertNotIn('Location', r.headers)
        self.assertIn('noindex', r.headers['X-Robots-Tag'])

    def test_other_hosts_have_no_redirect_or_loop(self):
        for host in ("mbstudio.scena.life", "localhost", "scenaonline-preview.vercel.app",
                     "scenaonline.vercel.app.evil.example", "xscenaonline.vercel.app"):
            with self.subTest(host=host):
                response = self.request("/?page=scene&lang=ru", host=host)
                self.assertEqual(response.code, 200)
                self.assertEqual(response.body, b"existing handler")

    def test_post_actions_and_webhooks_are_not_redirected(self):
        for path in ("/", "/?page=booking&lang=ru", "/scena-telegram", "/scena-upload", "/auth/login", "/api/intake/start"):
            with self.subTest(path=path):
                response = self.request(path, method="POST")
                self.assertEqual(response.code, 200)
                self.assertEqual(response.body, b"existing POST handler")

    def test_private_routes_health_and_404_keep_existing_handlers(self):
        for path in ("/healthz", "/scena-photo/private", "/scena-download/private",
                     "/scena-media/private", "/auth/login", "/nonexistent"):
            with self.subTest(path=path):
                self.assertEqual(self.request(path).code, 200)

    def test_production_entrypoint_uses_redirect_gateway(self):
        entry = (Path(__file__).resolve().parents[1] / "deploy/start_web.py").read_text()
        self.assertIn("from scena_web.domain_redirect import serve", entry)


if __name__ == "__main__":
    unittest.main()
