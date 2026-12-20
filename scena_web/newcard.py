"""Independent SCENA platform card; no salon database or session bootstrap."""
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

from tornado.web import RequestHandler, StaticFileHandler

ROOT = Path(__file__).resolve().parents[1] / 'public' / 'newcard'
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; "
       "object-src 'none'; base-uri 'none'; frame-ancestors 'self'; form-action 'self'")


def headers(handler, *, indexable=False):
    handler.set_header('X-Content-Type-Options', 'nosniff')
    handler.set_header('X-Robots-Tag', 'index, follow, max-image-preview:large' if indexable else 'noindex, follow')
    handler.set_header('Referrer-Policy', 'strict-origin-when-cross-origin')
    handler.set_header('Content-Security-Policy', CSP)


@lru_cache(maxsize=1)
def document():
    return (ROOT / 'index.html').read_bytes()


def campaign_tags(query):
    return urlencode([(k,v) for k,v in parse_qsl(query,keep_blank_values=True)
                      if k.lower().startswith('utm_') or k.lower() in ('gclid','fbclid','yclid','msclkid','ttclid')])


class NewCard(RequestHandler):
    def get(self):
        # The legacy questionnaire is Russian. Route an explicit Romanian
        # request to the localized editor, without forwarding unrelated state.
        lang = self.get_query_argument('lang', '')
        if self.request.host_name.lower() == 'scena.life' and lang in ('ro','en'):
            tags = campaign_tags(self.request.query)
            self.set_header('Cache-Control', 'no-store')
            self.redirect(('/en/' if lang=='en' else '/') + ('?' + tags if tags else '') + '#anketa', status=302)
            return
        if self.request.path.endswith('/'):
            query = '?' + self.request.query if self.request.query else ''
            self.redirect('/newcard' + query, status=308)
            return
        indexable = self.request.host_name.lower() == 'scena.life'
        headers(self, indexable=indexable)
        self.set_header('Content-Type', 'text/html; charset=utf-8')
        self.set_header('Cache-Control', 'public, max-age=0, must-revalidate')
        markup = document()
        if indexable:
            markup = markup.replace(b'content="noindex,follow"', b'content="index, follow, max-image-preview:large"', 1)
        from .funnel import pilot
        self.finish(pilot(self, markup))

    def head(self):
        self.get()


class NewCardAssets(StaticFileHandler):
    def set_extra_headers(self, path):
        headers(self)
        self.set_header('Cache-Control', 'public, max-age=31536000, immutable')


class NewCardGallery(RequestHandler):
    def get(self, identifier=None):
        headers(self)
        self.set_header('Cache-Control', 'no-store')
        self.set_header('X-Robots-Tag', 'noindex, nofollow')
        self.set_header('Referrer-Policy', 'no-referrer')
        name = 'gallery.html' if identifier else 'gallery.js'
        self.set_header('Content-Type', 'text/html; charset=utf-8' if identifier else 'text/javascript; charset=utf-8')
        self.finish((ROOT / name).read_bytes())


def newcard_routes():
    return [
        (r'/newcard/?', NewCard),
        (r'/newcard/photos/([a-f0-9-]{36})', NewCardGallery),
        (r'/newcard/gallery.js', NewCardGallery),
        (r'/newcard/assets/(.*)', NewCardAssets, {'path': str(ROOT / 'assets')}),
    ]
