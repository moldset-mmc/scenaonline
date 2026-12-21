"""Bilingual entry points, share cards and in-editor locale navigation."""
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import unittest
from urllib.parse import urlsplit

from PIL import Image
from tornado.testing import AsyncHTTPTestCase
from tornado.web import Application

from scena_web.domain_redirect import with_legacy_redirects
from scena_web.newcard import newcard_routes
from scena_web.platform import DESCRIPTIONS, ORIGIN, SHARE_IMAGE


class Page(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.tags = {}
        self.links = []
        self.lang = None
        self.feed(body.decode("utf-8"))

    def handle_starttag(self, name, attrs):
        fields = dict(attrs)
        if name == 'meta':
            key = fields.get('name') or fields.get('property')
            if key:
                self.tags.setdefault(key, []).append(fields.get('content'))
        elif name == 'a':
            self.links.append(fields)
        elif name == 'html':
            self.lang = fields.get('lang')


class EntryPoints(AsyncHTTPTestCase):
    def get_app(self):
        return with_legacy_redirects(Application(newcard_routes()))

    def page(self, path):
        reply = self.fetch(path, headers={'Host': 'scena.life'}, follow_redirects=False)
        self.assertEqual(reply.code, 200)
        return Page(reply.body)

    def test_podium_keeps_the_requested_language(self):
        for podium, locale, editor in (
                ('/podium', 'ro', '/#anketa'), ('/ru/podium', 'ru', '/ru/#anketa')):
            for suffix in ('', '/'):
                page = self.page(podium + suffix)
                self.assertEqual(page.lang, locale)
                self.assertEqual([a['href'] for a in page.links
                                  if a.get('href', '').endswith('#anketa')], [editor])
                self.assertNotIn('/newcard', [a.get('href') for a in page.links])
                self.assertEqual(self.page(urlsplit(editor).path).lang, locale)

    def test_one_description_and_one_image_per_network(self):
        expected = {
            'ro': DESCRIPTIONS['ro'].replace('personală, fără înregistrare.', 'personală. Pentru descărcare, confirmă adresa de e-mail.'),
            'ru': DESCRIPTIONS['ru'].replace('бесплатно, без регистрации.', 'бесплатно. Для скачивания подтвердите почту.'),
        }
        for path, locale in (('/', 'ro'), ('/ru/', 'ru')):
            tags = self.page(path).tags
            for name in ('description', 'og:description', 'twitter:description'):
                self.assertEqual(tags[name], [expected[locale]])
            for name in ('og:image', 'twitter:image'):
                self.assertEqual(tags[name], [ORIGIN + SHARE_IMAGE])
            self.assertEqual(tags['og:url'], [ORIGIN + path])

    def test_shared_preview_is_a_real_versioned_image(self):
        self.assertEqual(self.page('/newcard').tags['og:image'], [ORIGIN + SHARE_IMAGE])
        result = self.fetch(SHARE_IMAGE, headers={'Host': 'scena.life'})
        self.assertEqual(result.code, 200)
        self.assertEqual(result.headers['Content-Type'].split(';')[0], 'image/jpeg')
        self.assertIn(sha256(result.body).hexdigest()[:16], SHARE_IMAGE)
        with Image.open(BytesIO(result.body)) as cover:
            self.assertEqual(cover.size, (1200, 630))
            cover.verify()

    @unittest.skipUnless(shutil.which('node'), 'Requires Node')
    def test_language_switch_retains_only_campaign_tags(self):
        source = Path(__file__).parents[1] / 'scena_web' / 'anketa.js'
        snippet = source.read_text(encoding='utf-8').split('function useEditorLocale(')[0]
        script = """
const assert = require('node:assert/strict');
for (const [next, current, path] of [['ru','ro','/ru/'],['ro','ru','/']]) {
  for (const hash of ['', '#anketa']) {
    let visited, language, inPlace = false;
    const search = '?lang=' + current + '&utm_source=one&utm_content=&admin=1&lang=ru&utm_source=two&gclid=a%2Bb';
    global.location = {protocol:'https:', search, hash, assign:url=>{visited=url}};
    global.history = {state:null,replaceState:(s,t,url)=>{inPlace=true;visited=url}};
    changeSceneLocale(next, current, value=>{language=value});
    assert.equal(visited,path+'?utm_source=one&utm_content=&utm_source=two&gclid=a%2Bb'+hash);
    assert.equal(inPlace,hash==='#anketa');
    assert.equal(language,hash ? next : undefined);
  }
}
"""
        subprocess.run(['node', '-'], input=snippet + script, text=True, check=True, timeout=15)
