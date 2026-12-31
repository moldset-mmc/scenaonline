"""SCENA platform public documents, isolated from MB Studio settings and data.

The reviewed QR export stays intact. Only the public language roots receive
the home presentation. The private device viewer keeps its original shell.
"""
from functools import lru_cache
import hashlib
import html
from pathlib import Path
import re
from urllib.parse import parse_qsl, urlencode

from tornado.routing import Matcher, Rule
from tornado.web import RequestHandler

ORIGIN = 'https://scena.life'
STUDIO_IMAGE = '/mb-studio-f40156e564208ea25ca9.webp'
SHARE_IMAGE = '/newcard/assets/scena-share.f3ec53ef651547c2.jpg'
ROOT = Path(__file__).resolve().parents[1] / 'public' / 'platform' / 'index.html'
SA_ROOT = '/serghei-afanasenco/'
SA_PAGES = (SA_ROOT.rstrip('/'), SA_ROOT)
SA_IMAGES = {SA_ROOT + name: name for name in (
    'r5-0.png', 'r5-1.jpeg', 'r5-2.jpeg', 'r5-3.jpeg', 'r5-4.png', 'r5-5.png',
    'r5-6.png', 'r5-7.png', 'r5-8.png', 'r5-9.png', 'r5-10.jpeg', 'cover-r8.jpeg',
)}
MMC_PATHS = ('/mmc', '/mmc/')
INDEX = 'index, follow, max-image-preview:large'
NOINDEX = 'noindex, follow'
PAGES = {'/': 'ro', '/ru/': 'ru'}
DESCRIPTIONS = {
    'ro': 'SCENA.LIFE — un spațiu pentru frumusețe, conexiuni și afacerea ta. Descoperă platforma și creează gratuit Scena mea — image card personală, fără înregistrare.',
    'ru': 'SCENA.LIFE — пространство красоты, знакомств и своего дела. Познакомьтесь с платформой и создайте «Мою сцену» — личную image card бесплатно, без регистрации.',
}


class PlatformReadMatcher(Matcher):
    def match(self, request):
        if request.method not in ('GET', 'HEAD'):
            return None
        # Retain explicit legacy salon/query links and private actions.
        query = dict(parse_qsl(request.query, keep_blank_values=True))
        if request.path == '/' and (query.get('page', 'scene') != 'scene' or query.get('admin') == '1'):
            return None
        if request.path in SA_PAGES or request.path in SA_IMAGES:
            return {} if request.host_name.lower() == 'scena.life' else None
        if request.path in MMC_PATHS or request.path in ('/my-card/', '/my-card/sw.js', STUDIO_IMAGE):
            return {}
        if request.path in ('/', '/robots.txt', '/sitemap.xml', '/llms.txt') or re.fullmatch(r'/(ro|ru|en)(/newcard)?/?', request.path):
            return {}
        return None


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError('Reviewed platform artifact changed; rebuild and review the integration')
    return text.replace(old, new, 1)


@lru_cache(maxsize=4)
def document(locale, *, home=False):
    path = '/ru/' if locale == 'ru' else '/'
    source = ROOT.read_bytes()
    if hashlib.sha256(source).hexdigest() != 'a989b7e828c5f6fc7ba2691d9ce14459e75721acdb8b2ee325364bb4ced25280':
        raise RuntimeError('Platform source differs from the reviewed card export artifact')
    markup = source.decode('utf-8')
    markup = replace_once(markup, '<html lang="ro">', f'<html lang="{locale}">')
    markup = replace_once(markup, 'content="noindex,follow"', f'content="{INDEX}"')
    markup = replace_once(markup, '<link rel="canonical" href="https://scena.life/newcard">', '<link rel="canonical" href="'+ORIGIN+path+'">')
    markup = replace_once(markup, '<meta property="og:url" content="https://scena.life/newcard">', '<meta property="og:url" content="'+ORIGIN+path+'">')
    markup = re.sub(r'<meta name="description" content="[^"]*">', '<meta name="description" content="'+html.escape(DESCRIPTIONS[locale], quote=True)+'">', markup, count=1)
    title = 'SCENA.LIFE — у каждого своя сцена' if locale == 'ru' else 'SCENA.LIFE — fiecare are scena sa'
    markup = re.sub(r'<title>[^<]*</title>', '<title>'+title+'</title>', markup, count=1)
    markup = re.sub(r'<meta property="og:title" content="[^"]*">', '<meta property="og:title" content="'+title+'">', markup, count=1)
    markup = re.sub(r'<meta name="twitter:title" content="[^"]*">', '<meta name="twitter:title" content="'+title+'">', markup, count=1)
    markup = re.sub(r'<meta property="og:description" content="[^"]*">', '<meta property="og:description" content="'+html.escape(DESCRIPTIONS[locale],quote=True)+'">', markup, count=1)
    markup = re.sub(r'<meta name="twitter:description" content="[^"]*">', '<meta name="twitter:description" content="'+html.escape(DESCRIPTIONS[locale],quote=True)+'">', markup, count=1)
    markup = markup.replace('content="ro_MD"', 'content="ru_MD"' if locale == 'ru' else 'content="ro_MD"', 1)
    alternates = ''.join(f'<link rel="alternate" hreflang="{lang}" href="{ORIGIN}{url}">' for lang,url in [('ro','/'),('ru','/ru/'),('x-default','/')])
    # Exported-card templates also contain a closing head tag inside JS strings.
    markup = markup.replace('</head>', alternates+'</head>', 1)
    # Production uses the existing same-origin intake API, never a mocked success.
    start = markup.index('<script>window.__SCENA_PREVIEW__=true;')
    finish = markup.index('"use strict";', start)
    markup = markup[:start] + '<script>' + markup[finish:]
    markup = markup.replace("connect-src 'none';", "connect-src 'self';", 1)
    markup = replace_once(markup,
        'function eC(){try{return localStorage.getItem(Zg)==="ru"?"ru":"ro"}catch{return"ro"}}',
        'function eC(){return document.documentElement.lang==="ru"?"ru":"ro"}')
    markup = replace_once(markup, 'value:{locale:a,setLocale:t,t:(l,u)=>ot(a,l,u)}',
        'value:{locale:a,setLocale:l=>window.location.assign(l==="ru"?"/ru/":"/"),t:(l,u)=>ot(a,l,u)}')
    from .card_motion import apply_card_motion
    from .device_locale import render_device_locale
    markup = apply_card_motion(markup, replace_once)
    markup = render_device_locale(markup, replace_once)
    from .maker import integrate as add_maker_links
    if not home:
        markup = add_maker_links(markup, viewer=True)
    if home:
        from .home_polish import render_home
        from .anketa import render_editor
        from .anketa_contacts import render_contacts
        # The same content-addressed cover as /newcard. Never include a user's portrait.
        cover = ORIGIN + SHARE_IMAGE
        markup = markup.replace('</head>', (
            f'<meta property="og:image" content="{cover}">'
            '<meta property="og:image:type" content="image/jpeg">'
            '<meta property="og:image:width" content="1200">'
            '<meta property="og:image:height" content="630">'
            '<meta property="og:image:alt" content="SCENA.LIFE">'
            f'<meta name="twitter:image" content="{cover}">'
            '<meta name="twitter:image:alt" content="SCENA.LIFE"></head>'
        ), 1)
        # Permit only the public studio portrait in addition to inline images.
        markup = replace_once(markup, 'img-src data: blob:;', f'img-src data: blob: {ORIGIN}{STUDIO_IMAGE};')
        home_markup = render_home(markup, locale, DESCRIPTIONS[locale], replace_once, STUDIO_IMAGE)
        from .anketa_perf import compact_editor
        from .anketa_state import render_state
        editor = render_editor(home_markup, replace_once)
        editor = render_state(editor, replace_once)
        editor = render_contacts(editor, replace_once)
        from .pdf_tools import integrate
        editor = integrate(editor, replace_once)
        return compact_editor(add_maker_links(editor), replace_once).encode("utf-8")

    # Keep the device viewer separate from public homepage content.
    heading = 'Всегда на сцене' if locale == 'ru' else 'Mereu pe scenă'
    instruction = ('Включите JavaScript, чтобы создать свою image card.' if locale == 'ru'
                   else 'Activează JavaScript pentru a crea image card personală.')
    fallback = (
        f'<noscript><main><h1>{heading}</h1><p>{html.escape(DESCRIPTIONS[locale])}</p>'
        f'<p>{instruction}</p><nav aria-label="Language">'
        '<a href="/" lang="ro" hreflang="ro">Română</a> '
        '<a href="/ru/" lang="ru" hreflang="ru">Русский</a></nav></main></noscript>'
    )
    markup = replace_once(markup,
        '<noscript>Activează JavaScript pentru a descoperi SCENA.LIFE și a crea image card personală.</noscript>',
        fallback)
    return markup.encode('utf-8')


def registry_page(handler, page, *, viewer=False):
    if handler.request.host_name.lower() != 'scena.life':
        return page
    from .registry_anketa import apply
    handler.set_header('Cache-Control', 'private, no-store')
    handler.set_header('Vercel-CDN-Cache-Control', 'no-store')
    return apply(page, viewer)


class PlatformDocument(RequestHandler):
    def get(self):
        path = self.request.path
        self.set_header('X-Content-Type-Options', 'nosniff')
        self.set_header('Referrer-Policy', 'strict-origin-when-cross-origin')
        self.set_header('Cache-Control', 'public, max-age=0, must-revalidate')
        self.set_header('X-Robots-Tag', NOINDEX)
        query = dict(parse_qsl(self.request.query, keep_blank_values=True))
        if path in SA_PAGES or path in SA_IMAGES:
            folder = ROOT.parents[1] / 'tenants' / 'serghei-afanasenco'
            self.set_header('Cache-Control', 'public, max-age=0, must-revalidate')
            self.set_header('Referrer-Policy', 'no-referrer')
            if path in SA_IMAGES:
                name = SA_IMAGES[path]
                self.set_header('Content-Type', 'image/png' if name.endswith('.png') else 'image/jpeg')
                self.finish((folder / name).read_bytes())
                return
            self.set_header('Content-Type', 'text/html; charset=utf-8')
            self.set_header('Content-Security-Policy', "frame-ancestors 'none'")
            self.finish((folder / 'index.html').read_bytes())
            return
        if path in MMC_PATHS:
            self.set_header('Content-Type', 'text/html; charset=utf-8')
            self.set_header('Cache-Control', 'no-store')
            self.set_header('Vercel-CDN-Cache-Control', 'no-store')
            self.set_header('Content-Security-Policy', (
                "default-src 'none'; img-src data: blob:; font-src data:; "
                "style-src 'unsafe-inline'; script-src 'unsafe-inline' https://scena.life/card-pdf/mmc-v1.js; "
                "connect-src https://scena.life/card-pdf/mmc-v1.pdf; "
                "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            ))
            self.finish((ROOT.parents[1] / 'tenants' / 'mmc' / 'index.html').read_bytes())
            return
        if path == STUDIO_IMAGE:
            # Constant file, content-addressed and served only on platform hosts.
            self.set_header('Content-Type', 'image/webp')
            self.set_header('Cache-Control', 'public, max-age=31536000, immutable')
            self.finish(Path(__file__).with_name(STUDIO_IMAGE[1:]).read_bytes())
            return
        if path == '/my-card/sw.js':
            self.set_header('Content-Type', 'application/javascript; charset=utf-8')
            self.finish((ROOT.parent / 'device-card-sw.js').read_bytes())
            return
        if path == '/my-card/':
            locale = 'ru' if query.get('lang') == 'ru' else 'ro'
            private = document(locale).decode('utf-8')
            private = private.replace('content="' + INDEX + '"', 'content="noindex,nofollow"', 1)
            private = private.replace('connect-src \'self\';', "connect-src 'self'; worker-src 'self';", 1)
            private = private.replace('</head>', '<meta name="scena-device-shell" content="1"></head>', 1)
            self.set_header('Content-Type', 'text/html; charset=utf-8')
            self.set_header('X-Robots-Tag', 'noindex, nofollow')
            self.finish(registry_page(self, private.encode('utf-8'), viewer=True))
            return
        if path in ('/ro', '/ro/') or path == '/ru':
            target = '/ru/' if path == '/ru' else '/'
            self.redirect(target + ('?' + self.request.query if self.request.query else ''), status=308)
            return
        if path in ('/en','/en/') or (path == '/' and query.get('lang') == 'en'):
            if path != '/en/':
                from .newcard import campaign_tags
                tags = campaign_tags(self.request.query)
                self.redirect('/en/' + ('?' + tags if tags else ''),status=302)
                return
            from .campaign_en import english_document
            from .funnel import pilot
            self.set_header('Content-Type','text/html; charset=utf-8')
            self.set_header('X-Robots-Tag', NOINDEX)
            self.finish(pilot(self,registry_page(self,english_document())))
            return
        if path == '/' and query.get('lang') in ('ro', 'ru'):
            target = '/ru/' if query['lang'] == 'ru' else '/'
            remaining = [(k,v) for k,v in parse_qsl(self.request.query,keep_blank_values=True) if k != 'lang']
            self.redirect(target + ('?' + urlencode(remaining) if remaining else ''), status=308)
            return
        if path == '/robots.txt':
            self.set_header('Content-Type', 'text/plain; charset=utf-8')
            self.finish('User-agent: *\nAllow: /\nDisallow: /auth/\nDisallow: /api/\nDisallow: /scena-download/\nDisallow: /scena-upload\nDisallow: /scena-photo/\nDisallow: /scena-telegram\nDisallow: /healthz\nDisallow: /newcard/photos/\nDisallow: /*?*page=admin\nDisallow: /*?*admin=1\n\nSitemap: '+ORIGIN+'/sitemap.xml\n')
            return
        if path == '/sitemap.xml':
            self.set_header('Content-Type', 'application/xml; charset=utf-8')
            alternates = ''.join(f'<xhtml:link rel="alternate" hreflang="{lang}" href="{ORIGIN}{url}" />' for lang,url in [('ro','/'),('ru','/ru/'),('x-default','/')])
            self.finish('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">'+''.join('<url><loc>'+ORIGIN+url+'</loc>'+alternates+'</url>' for url in PAGES)+'<url><loc>'+ORIGIN+'/newcard</loc></url>'+podium_urls()+'</urlset>')
            return
        if path == '/llms.txt':
            self.set_header('Content-Type', 'text/plain; charset=utf-8')
            self.finish('# SCENA.LIFE\n\nPlatforma SCENA.LIFE.\n\n- [Română]('+ORIGIN+'/)\n- [Русский]('+ORIGIN+'/ru/)\n- [New card]('+ORIGIN+'/newcard)\n')
            return
        if path not in PAGES:
            # No fictitious English translation or duplicate localized intake page.
            self.set_status(404)
            self.set_header('Content-Type', 'text/html; charset=utf-8')
            self.finish('<!doctype html><html lang="en"><head><meta name="robots" content="noindex,follow"><title>SCENA.LIFE</title></head><body><h1>Page not available</h1><a href="/">Română</a> <a href="/ru/">Русский</a></body></html>')
            return
        self.set_header('Content-Type', 'text/html; charset=utf-8')
        self.set_header('X-Robots-Tag', INDEX)
        from .funnel import pilot
        self.finish(pilot(self, registry_page(self, document(PAGES[path], home=True))))

    def head(self):
        self.get()


def podium_urls():
    from .podium import sitemap_xml
    return sitemap_xml(ORIGIN)


def platform_rules():
    from .podium import podium_rules
    # The podium is a platform page too; its matcher answers only its own paths,
    # so the reviewed landing artifact and the language roots keep their handler.
    from .funnel import routes
    from .pdf_tools import pdf_routes
    return [Rule(PlatformReadMatcher(), PlatformDocument)] + pdf_routes() + podium_rules() + routes()
