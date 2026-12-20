"""Public host routing for the platform and the legacy salon.

Only public GET/HEAD routes move. POST actions, Telegram webhooks, health checks
and private media/download endpoints retain their existing handlers.
"""
from __future__ import annotations

import asyncio
import os
import re
from urllib.parse import parse_qsl, urlencode
from tornado.routing import Matcher, Rule
from tornado.web import RequestHandler

from scena_urls import LANGUAGES, SLUGS, public_path, query_from_path
from .platform import ORIGIN as PLATFORM_ORIGIN, PlatformDocument, platform_rules

LEGACY_HOST = "scenaonline.vercel.app"
PUBLIC_ORIGIN = "https://mbstudio.scena.life"
PUBLIC_DOCUMENTS = frozenset(("/", "/robots.txt", "/sitemap.xml", "/llms.txt"))

# Only real equivalents on the platform. A salon URL is never a homepage alias.
PLATFORM_TARGETS = {
    "/": "/", "/ro": "/", "/ro/": "/", "/ru": "/ru/", "/ru/": "/ru/",
    "/newcard": "/newcard", "/newcard/": "/newcard",
    "/podium": "/podium", "/podium/": "/podium",
    "/ru/podium": "/ru/podium", "/ru/podium/": "/ru/podium",
}
SALON_PARAM = {"portfolio": "view", "posts": "destination", "booking": "service",
               "course": "service", "post": "post"}


class PublicReadMatcher(Matcher):
    def __init__(self, extra_paths=()):
        self.extra_paths = extra_paths

    def match(self, request):
        if request.method in ("GET", "HEAD") and (
            request.path in PUBLIC_DOCUMENTS or request.path in self.extra_paths
            or request.path.startswith("/scena-assets/")
            or request.path == '/card' or request.path.startswith('/card/')
            or re.match(r'^/(ru|ro|en)(/|$)', request.path)
        ):
            return {}
        return None


class LegacyAlias(PlatformDocument):
    """The old Vercel address has links to two different public sites."""

    def get(self):
        path = self.request.path
        if path == "/robots.txt":
            return super().get()
        if path in ("/sitemap.xml", "/llms.txt"):
            return self.move(PLATFORM_ORIGIN, path)

        pairs = parse_qsl(self.request.query, keep_blank_values=True)
        # Do not relay arbitrary parameters or ambiguous destinations to another host.
        params = dict(pairs)
        keys = [key for key, _ in pairs]
        if "admin" in params or keys.count("page") > 1 or keys.count("lang") > 1:
            return self.not_found()
        tracking = [(k, v) for k, v in pairs
                    if k.startswith("utm_") or k in ("gclid", "fbclid", "yclid", "ttclid", "msclkid")]
        page = params.get("page", "scene")
        lang = params.get("lang", "ro")
        if path in PLATFORM_TARGETS and page == "scene":
            target = PLATFORM_TARGETS[path]
            if path == "/" and lang == "ru":
                target = "/ru/"
            return self.move(PLATFORM_ORIGIN, target, tracking)

        if path.startswith(("/scena-assets/", "/card/")) or path == "/card":
            version = [(k, v) for k, v in pairs if k in ("v", "version")]
            return self.move(PUBLIC_ORIGIN, "/card/" if path == "/card" else path,
                             tracking + version)

        # Public salon links may use the original query form or a localized path.
        if path in ("/", "/ru", "/ru/", "/ro", "/ro/", "/en", "/en/"):
            lang = path.strip("/") or lang
            if lang not in LANGUAGES or page not in SLUGS:
                return self.not_found()
            data = {"page": page, "lang": lang}
        else:
            data = query_from_path(path)
            if not data:
                return self.not_found()
        key = SALON_PARAM.get(data["page"])
        if key in params and key not in data:
            data[key] = params[key]
        target = public_path(data)
        if target.startswith("/?"):
            return self.not_found()
        return self.move(PUBLIC_ORIGIN, target, tracking)

    def move(self, origin, target, pairs=()):
        if pairs:
            target += ("&" if "?" in target else "?") + urlencode(pairs)
        self.set_header("Cache-Control", "public, max-age=300")
        self.redirect(origin + target, status=308)

    def not_found(self):
        self.set_status(404)
        self.set_header("Cache-Control", "no-store")
        self.set_header("X-Robots-Tag", "noindex, follow")
        self.set_header("Content-Type", "text/plain; charset=utf-8")
        self.finish("Not found")


class LegacyPublicRedirect(RequestHandler):
    def get(self):
        # request.uri retains path, query ordering, encoding and language.
        # The origin is a constant, never a forwarded Host or user parameter.
        self.set_header("Cache-Control", "public, max-age=300")
        target = self.request.uri
        if self.request.path == '/' and self.request.query:
            target = public_path(dict(parse_qsl(self.request.query, keep_blank_values=True)))
        self.redirect(PUBLIC_ORIGIN + target, status=308)

    def head(self):
        self.get()


def with_legacy_redirects(application):
    from .tenants import TenantDocument, tenant_hosts
    from .funnel_mail import Daily, Health
    # Vercel can target the primary deployment alias. Only the scheduler may run it.
    application.add_handlers(r'.*', [(r'/api/internal/scena-daily', Daily)])
    application.add_handlers(re.escape('scena.life'), [(r'/api/funnel/notifications/status', Health)])
    # Exact platform routes must precede the legacy salon redirects.
    # MB Studio retains its own origin, database, SEO and application handlers.
    application.add_handlers(re.escape('scena.life'), platform_rules())
    # Level-1 tenants: a static card per host, served by this deployment only.
    for host, tenant in tenant_hosts().items():
        application.add_handlers(re.escape(host), [
            (r'/', TenantDocument, {'tenant': tenant}),
            (r'/(.*)', TenantDocument, {'tenant': tenant}),
        ])
    application.add_handlers(re.escape(LEGACY_HOST), [
        Rule(PublicReadMatcher(PLATFORM_TARGETS), LegacyAlias),
    ])
    application.add_handlers(re.escape('scena.life'), [Rule(PublicReadMatcher(), LegacyPublicRedirect)])
    return application


async def serve():
    # Same startup contract as scena_web.server.serve, with routing installed
    # before listen. No changes to renderer, forms, authentication or persistence.
    from .server import application, bootstrap
    with_legacy_redirects(application()).listen(
        int(os.environ.get("PORT", "80")), address="0.0.0.0", max_buffer_size=4*1024*1024
    )
    await asyncio.to_thread(bootstrap.initialize)
    from .funnel import initialize_pilot
    await asyncio.to_thread(initialize_pilot)
    from .funnel_mail import worker
    await worker()
    await asyncio.Event().wait()
