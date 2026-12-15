"""The studio samples stay on the public pages and the export keeps its offline font."""
from base64 import b64decode
from hashlib import sha256
import re
import unittest

from scena_web.anketa_perf import compact_editor
from scena_web.platform import ROOT, STUDIO_IMAGE, document, replace_once


CARD_SHA256 = 'fc7983480e8664a60fb5358adbfe470b3fd6f92b2631e0bb2aca2630bb474fdf'


class EditorAssetTests(unittest.TestCase):
    def test_home_shares_one_original_card_and_lazy_loads_the_site_portrait(self):
        for lang in ('ro', 'ru'):
            with self.subTest(lang=lang):
                page = document(lang, home=True).decode('utf-8')
                initial, scripts = page.split('<body>', 1)[1].split('<script>', 1)
                image = re.search(r'<figure><img [^>]*src="data:image/webp;base64,([^"]+)"', initial)[1]
                self.assertEqual(sha256(b64decode(image, validate=True)).hexdigest(), CARD_SHA256)
                self.assertEqual(page.count(image), 1)
                self.assertNotIn(image, document(lang).decode('utf-8'))
                self.assertIn('const scenePhoto = document.querySelector("#root .scena-static img").src', scripts)
                self.assertIn('h("img",{src:scenePhoto,width:800,height:1000', scripts)
                self.assertNotIn(STUDIO_IMAGE, initial)
                self.assertEqual(scripts.count(STUDIO_IMAGE), 1)
                self.assertIn('src: r === "cover" && location.hash !== "#anketa" ? '
                              f'"{STUDIO_IMAGE}" : undefined', scripts)
                self.assertIn('width: 1122, height: 1402, loading: "lazy", decoding: "async"', scripts)

    def test_home_reuses_the_exact_offline_font(self):
        bundle = ROOT.read_text(encoding='utf-8')
        font = re.search(r'var Xf="(data:font/woff2;base64,[^"]+)"', bundle)[1]
        for lang in ('ro', 'ru'):
            with self.subTest(lang=lang):
                markup = document(lang, home=True).decode('utf-8')
                self.assertEqual(markup.count(font), 1)
                sheet = markup.split('<style id="scena-base">', 1)[1].split('</style>', 1)[0]
                self.assertIn(f"url('{font}')", sheet)
                self.assertIn('document.getElementById("scena-base").textContent', markup)
                self.assertNotIn('fetch(Xf)', markup)
                self.assertEqual(compact_editor(markup, replace_once), markup)
                self.assertNotIn(b'id="scena-base"', document(lang))

    def test_different_fonts_are_never_merged(self):
        fixture = (
            "font-family: Manrope; src: url('data:font/woff2;base64,CCC=');"
            'var Xf="data:font/woff2;base64,DDD=",Zf=1;'
        )
        self.assertEqual(compact_editor(fixture, replace_once), fixture)

    def test_deep_link_arrival_is_localized_and_expires(self):
        for lang, status in [('ro', 'Se încarcă cartea de vizită…'), ('ru', 'Загружаем визитку…')]:
            with self.subTest(lang=lang):
                page = document(lang, home=True).decode('utf-8')
                head, body = page.split('</head><body>', 1)
                self.assertIn('if (location.hash === "#anketa")', head)
                self.assertIn('setTimeout(finish, 4000)', head)
                self.assertIn('classList.remove("scena-entering")', head)
                self.assertIn(f'<strong>SCENA.LIFE</strong>{status}', body)
                self.assertIn('<div id="root"><div class="scena-static">', body)
                self.assertNotIn(b'scena-entering', document(lang))
