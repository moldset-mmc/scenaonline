import re
import unittest
from xml.etree import ElementTree

from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application, RequestHandler

from scena_web.domain_redirect import with_legacy_redirects
from scena_web.newcard import newcard_routes


class Salon(RequestHandler):
    def get(self, *args):
        self.write('unchanged salon handler')
    def post(self, *args):
        self.write('unchanged post handler')


class PlatformIsolationTests(AsyncHTTPTestCase):
    def get_app(self):
        return with_legacy_redirects(Application([*newcard_routes(),(r'/.*',Salon)]))

    def get(self,path,host='scena.life',**kwargs):
        return self.fetch(path,headers={'Host':host},follow_redirects=False,**kwargs)

    def test_root_is_platform_with_own_canonical_and_romanian_default(self):
        r=self.get('/')
        self.assertEqual(r.code,200)
        self.assertNotIn('Location',r.headers)
        self.assertIn(b'<html lang="ro">',r.body)
        self.assertIn(b'<link rel="canonical" href="https://scena.life/">',r.body)
        self.assertIn(b'<meta property="og:url" content="https://scena.life/">',r.body)
        self.assertNotIn('noindex',r.headers['X-Robots-Tag'])
        self.assertIn(b'content="index, follow, max-image-preview:large"',r.body)
        self.assertNotIn(b'window.fetch=async function',r.body)
        self.assertNotIn(b'window.__SCENA_PREVIEW__=true',r.body)
        self.assertNotIn('Set-Cookie',r.headers)
        self.assertIn(b"connect-src 'self'",r.body)

    def test_russian_is_self_canonical_with_reciprocal_hreflang(self):
        r=self.get('/ru/')
        self.assertEqual(r.code,200)
        self.assertIn(b'<html lang="ru">',r.body)
        self.assertIn(b'<link rel="canonical" href="https://scena.life/ru/">',r.body)
        for path in ('/','/ru/'):
            body=self.get(path).body
            for lang,url in [('ro','/'),('ru','/ru/'),('x-default','/')]:
                self.assertIn(f'hreflang="{lang}" href="https://scena.life{url}"'.encode(),body)

    def test_localized_styled_home_before_react(self):
        for path, heading in (('/', 'Mereu pe scenă.'), ('/ru/', 'Всегда на сцене.')):
            with self.subTest(path=path):
                body = self.get(path).body.decode()
                initial = body.split('<body>', 1)[1].split('<script>', 1)[0]
                self.assertEqual(initial.count('<h1>'), 1)
                self.assertIn(f'<h1>{heading}</h1>', re.sub(r'</?em>', '', initial.split('<noscript>')[0]))
                self.assertIn('<div id="root"><div class="scena-static">', initial)
                self.assertIn('<noscript><small>', initial)
                self.assertIn('href="/" lang="ro"', initial)
                self.assertIn('href="/ru/" lang="ru"', initial)
                self.assertIn('<style id="scena-polish">', body)
                self.assertNotIn('href="#example"', initial)
                photo = re.search(r'src="(data:image/webp;base64,[^"]+)"', initial).group(1)
                self.assertEqual(initial.count(photo), 1)
                self.assertNotIn(f'photo:"{photo}",photoY:35,theme:u', body)
                self.assertIn('photo:scenePhoto,photoY:35,theme:u', body)
                self.assertIn('onShowSide:showSide', body)
                self.assertIn('scena.home.switch.v1', body)
                self.assertNotIn('parentLang(', body)
                self.assertNotIn('offline-notice', body)

    def test_polish_is_limited_to_the_public_language_roots(self):
        for path in ('/my-card/', '/my-card/?lang=ru', '/newcard', '/podium', '/ru/podium'):
            with self.subTest(path=path):
                response = self.get(path)
                self.assertEqual(response.code, 200)
                self.assertNotIn(b'scena-polish', response.body)
                self.assertNotIn(b'scena.home.switch.v1', response.body)
                if path.startswith('/my-card/'):
                    self.assertIn(b'<div id="root"></div><noscript>', response.body)

    def test_normalization_preserves_tracking_and_stays_on_platform(self):
        for path,target in [('/ro/','/'),('/ro','/'),('/ru','/ru/'),('/?lang=ru&utm_source=test','/ru/?utm_source=test'),('/?lang=ro','/')]:
            r=self.get(path)
            self.assertEqual(r.code,308)
            self.assertEqual(r.headers['Location'],target)

    def test_unpublished_language_routes_do_not_redirect_to_salon(self):
        for path in ('/en','/en/','/en/newcard','/ro/newcard','/ru/newcard'):
            r=self.get(path)
            self.assertEqual(r.code,404)
            self.assertNotIn('Location',r.headers)
            self.assertIn('noindex',r.headers['X-Robots-Tag'])

    def test_salon_hosts_and_pages_are_unchanged(self):
        for path in ('/','/ru/','/ro/','/en/','/robots.txt','/sitemap.xml'):
            r=self.get(path,'mbstudio.scena.life')
            self.assertEqual(r.code,200)
            self.assertEqual(r.body,b'unchanged salon handler')
        legacy=self.get('/ru/makiyazh/')
        self.assertEqual(legacy.code,308)
        self.assertEqual(legacy.headers['Location'],'https://mbstudio.scena.life/ru/makiyazh/')
        old=self.get('/','scenaonline.vercel.app')
        self.assertEqual(old.code,308)
        self.assertEqual(old.headers['Location'],'https://scena.life/')

    def test_private_and_post_routes_retain_their_handlers(self):
        for path in ('/','/scena-telegram','/api/intake/start'):
            r=self.get(path,method='POST',body='')
            self.assertEqual(r.code,200)
            self.assertEqual(r.body,b'unchanged post handler')
        for path in ('/healthz','/scena-download/'+'a'*64):
            self.assertEqual(self.get(path).body,b'unchanged salon handler')

    def test_search_documents_have_no_salon_urls_and_valid_xml(self):
        robots=self.get('/robots.txt')
        self.assertEqual(robots.code,200)
        self.assertIn(b'Sitemap: https://scena.life/sitemap.xml',robots.body)
        self.assertNotIn(b'mbstudio',robots.body)
        sitemap=self.get('/sitemap.xml')
        root=ElementTree.fromstring(sitemap.body)
        urls=[e.text for e in root.findall('{*}url/{*}loc')]
        self.assertEqual(urls,[
            'https://scena.life/', 'https://scena.life/ru/', 'https://scena.life/newcard',
            'https://scena.life/podium', 'https://scena.life/ru/podium',
        ])
        for url in urls:
            r=self.get(url.removeprefix('https://scena.life'))
            self.assertEqual(r.code,200)
            self.assertNotIn('noindex',r.headers['X-Robots-Tag'])
            self.assertIn(f'<link rel="canonical" href="{url}">'.encode(),r.body)

    def test_newcard_is_indexable_only_on_platform_not_preview_or_salon(self):
        for host,indexable in [('scena.life',True),('mbstudio.scena.life',False),('preview.vercel.app',False)]:
            r=self.get('/newcard',host)
            self.assertEqual(r.code,200)
            self.assertEqual('noindex' not in r.headers['X-Robots-Tag'],indexable)
            self.assertEqual(b'content="noindex,follow"' not in r.body,indexable)
            self.assertIn(b'<link rel="canonical" href="https://scena.life/newcard">',r.body)
        r=self.fetch('/newcard',headers={'Host':'preview.vercel.app','X-Forwarded-Host':'scena.life'},follow_redirects=False)
        self.assertIn('noindex',r.headers['X-Robots-Tag'])

    def test_card_viewer_only_serves_the_platform_and_keeps_local_cards_private(self):
        for url, language in [('/my-card/', 'ro'), ('/my-card/?lang=ru', 'ru')]:
            with self.subTest(url=url):
                reply = self.get(url)
                self.assertEqual(reply.code, 200)
                self.assertIn(f'<html lang="{language}">'.encode(), reply.body)
                self.assertIn(b'name="scena-device-shell"', reply.body)
                self.assertIn(b"worker-src 'self'", reply.body)
                self.assertIn('noindex', reply.headers['X-Robots-Tag'])
                self.assertEqual(self.get(url, method='HEAD').body, b'')
        worker = self.get('/my-card/sw.js')
        self.assertIn('javascript', worker.headers['Content-Type'])
        self.assertIn(b'/my-card/', worker.body)
        for path in ('/my-card/', '/my-card/sw.js'):
            self.assertEqual(self.get(path, 'makeup.scena.life').body, b'unchanged salon handler')
            self.assertEqual(self.get(path, 'mbstudio.scena.life').body, b'unchanged salon handler')
        self.assertNotIn(b'/my-card/', self.get('/sitemap.xml').body)

    def test_head_has_same_status_and_no_body(self):
        for path in ('/','/ru/','/robots.txt','/sitemap.xml','/newcard'):
            r=self.get(path,method='HEAD')
            self.assertEqual(r.code,200)
            self.assertEqual(r.body,b'')


if __name__=='__main__':unittest.main()
