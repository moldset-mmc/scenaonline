from hashlib import sha256
import re
import unittest
from xml.etree import ElementTree

from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application, RequestHandler

from scena_web.domain_redirect import with_legacy_redirects
from scena_web.newcard import newcard_routes
from scena_web.platform import ROOT


STUDIO_SHA256 = 'f40156e564208ea25ca962999ed32301a52f8b13b76af96774244da2b54963ce'
STUDIO_IMAGE = f'/mb-studio-{STUDIO_SHA256[:20]}.webp'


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
                self.assertIn('<figcaption>MB Studio</figcaption>', initial)
                self.assertIn('name:"MB Studio",tagline:tx("Milana Borzova","Милана Борзова"),'
                              'photo:scenePhoto,photoY:35,theme:u},demonstration:!0', body)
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
                self.assertNotIn(b'studioCardUrl', response.body)
                self.assertNotIn(STUDIO_IMAGE.encode(), response.body)
                self.assertNotIn(STUDIO_IMAGE, response.headers.get('Content-Security-Policy', ''))
                if path.startswith('/my-card/'):
                    self.assertIn(b'<div id="root"></div><noscript>', response.body)

    def test_studio_examples_link_to_localized_card_and_case_to_site(self):
        for path in ('/', '/ru/'):
            with self.subTest(path=path):
                page = self.get(path).body.decode()
                self.assertNotIn('makeup.scena.life', page)
                self.assertIn('return locale==="ru"?"https://mbstudio.scena.life/card/?lang=ru":'
                              '"https://mbstudio.scena.life/card/?lang=ro"', page)
                self.assertIn('return locale==="ru"?"Открыть визитку MB Studio":'
                              '"Vezi cartea de vizită MB Studio"', page)
                for name, destination in (
                    ('studio-card-link', 'studioCardUrl(tx("ro","ru"))'),
                    ('example-title', 'studioCardUrl(locale)'),
                    ('journey-text-button', 'studioCardUrl(l)'),
                    ('stage-case scene-case-link', 'tx("https://mbstudio.scena.life/ro/", "https://mbstudio.scena.life/ru/")'),
                ):
                    # The same class is also used for unrelated editor actions.
                    props = re.findall(r'"a",\s*\{className:\s*"' + name + r'",([^}]+)', page)
                    links = [link for link in props if re.search(r'href:\s*' + re.escape(destination) + r'(?:,|$)', link)]
                    self.assertEqual(len(links), 1, name)
                    self.assertRegex(links[0], r'target:\s*"_blank"')
                    self.assertRegex(links[0], r'rel:\s*"noopener noreferrer"')

    def test_studio_image_has_exact_content_and_is_exclusive_to_platform(self):
        image = self.get(STUDIO_IMAGE)
        self.assertEqual(image.code, 200)
        self.assertEqual(image.headers['Content-Type'], 'image/webp')
        self.assertEqual(image.headers['Cache-Control'], 'public, max-age=31536000, immutable')
        self.assertEqual(sha256(image.body).hexdigest(), STUDIO_SHA256)
        head = self.get(STUDIO_IMAGE, method='HEAD')
        self.assertEqual(head.code, 200)
        self.assertEqual(head.body, b'')
        self.assertEqual(int(head.headers['Content-Length']), len(image.body))
        for host in ('mbstudio.scena.life', 'makeup.scena.life', 'preview.vercel.app'):
            with self.subTest(host=host):
                result = self.fetch(STUDIO_IMAGE, headers={'Host': host, 'X-Forwarded-Host': 'scena.life'},
                                    follow_redirects=False)
                self.assertEqual(result.body, b'unchanged salon handler')
        self.assertEqual(self.get(STUDIO_IMAGE, 'sofileroux.scena.life').code, 404)
        for other in ('/mb-card.webp', '/mb-studio.webp', STUDIO_IMAGE + '/'):
            self.assertEqual(self.get(other).body, b'unchanged salon handler')

    def test_only_home_csp_allows_the_single_studio_image_url(self):
        # The second policy belongs to the standalone HTML card export.
        policy = re.compile(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">')
        original, export = policy.findall(ROOT.read_text(encoding='utf-8'))
        base = original.replace("connect-src 'none';", "connect-src 'self';")
        home = base.replace('img-src data: blob:;', f'img-src data: blob: https://scena.life{STUDIO_IMAGE};')
        home = home.replace("script-src 'unsafe-inline';","script-src 'unsafe-inline' https://scena.life/card-pdf/registry-v1.js;")
        home = home.replace("connect-src 'self';", "connect-src 'self' https://create.scena.life/cabinet/anketa/;")
        viewer = base.replace("connect-src 'self';", "connect-src 'self'; worker-src 'self';")
        for path, expected in (('/', home), ('/ru/', home), ('/my-card/', viewer), ('/my-card/?lang=ru', viewer)):
            with self.subTest(path=path):
                self.assertEqual(policy.findall(self.get(path).body.decode()), [expected, export])

    def test_editor_is_limited_to_language_roots_and_uses_the_real_intake(self):
        for path in ('/', '/ru/'):
            with self.subTest(path=path):
                page = self.get(path).body.decode()
                self.assertEqual(page.count('<style id="scena-editor">'), 1)
                self.assertIn('id:"anketa"', page)
                self.assertIn('changeSceneLocale(l,a,t)', page)
                self.assertIn('connect-src \'self\'', page)
                self.assertNotIn('window.__SCENA_PREVIEW__=true', page)
                self.assertEqual(page.count('fetch("/api/intake/status"'), 1)
                self.assertIn('features:t==="booking"?["Визитка и QR","Запись на услуги"]', page)
                self.assertIn('intakeMessage(f,l,u)', page)
                self.assertIn('Number.isSafeInteger(Se.messageId)', page)
        for path in ('/my-card/', '/my-card/?lang=ru', '/newcard', '/podium', '/ru/podium'):
            with self.subTest(path=path):
                body = self.get(path).body
                self.assertNotIn(b'id="scena-editor"', body)
                self.assertNotIn(b'changeSceneLocale', body)

    def test_normalization_preserves_tracking_and_stays_on_platform(self):
        for path,target in [('/ro/','/'),('/ro','/'),('/ru','/ru/'),('/?lang=ru&utm_source=test','/ru/?utm_source=test'),('/?lang=ro','/')]:
            r=self.get(path)
            self.assertEqual(r.code,308)
            self.assertEqual(r.headers['Location'],target)

    def test_english_campaign_is_a_real_unindexed_editor(self):
        page=self.get('/en/?utm_source=youtube')
        self.assertEqual(page.code,200)
        self.assertIn('noindex',page.headers['X-Robots-Tag'])
        self.assertIn(b'<html lang="en">',page.body)
        self.assertIn(b'Create my card',page.body)
        self.assertIn(b'/api/funnel/client.js',page.body)
        self.assertEqual(self.get('/en?utm_source=youtube').headers['Location'],'/en/?utm_source=youtube')

    def test_unpublished_language_routes_do_not_redirect_to_salon(self):
        for path in ('/en/newcard','/ro/newcard','/ru/newcard'):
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
