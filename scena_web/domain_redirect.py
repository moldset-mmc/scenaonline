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
    "/sitemap.xml": "/sitemap.xml", "/llms.txt": "/llms.txt",
}
PAUSE_COPY = {
    "ro": ("Pagina nu a fost găsită",
           "Site-ul MB Studio este suspendat temporar. Acest link nu mai este activ.",
           "Deschide SCENA"),
    "ru": ("Страница не найдена",
           "Сайт MB Studio временно закрыт. Старая ссылка не работает.",
           "Перейти на SCENA"),
    "en": ("Page not found",
           "The MB Studio website is paused. This link is no longer active.",
           "Visit SCENA"),
}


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
    """Handle only public reads on scenaonline.vercel.app while MB Studio is paused."""

    def get(self):
        path = self.request.path
        if path == "/robots.txt":
            # Serve the platform's crawler rules locally, including its sitemap.
            return super().get()

        # Discovery files always point to their canonical URL, without a query.
        query = "" if path in ("/sitemap.xml", "/llms.txt") else self.request.query
        pairs = parse_qsl(query, keep_blank_values=True)
        language = path.split("/")[1]
        if language not in PAUSE_COPY:
            language = dict(pairs).get("lang", "ro")
        target = PLATFORM_TARGETS.get(path)
        salon = any((k == "page" and v != "scene") or k == "admin" for k, v in pairs)
        if not target or salon or language not in ("ro", "ru"):
            return self.paused(language if language in PAUSE_COPY else "ro")

        if path == "/" and language == "ru":
            target = "/ru/"
        # Never transfer arbitrary query data from the old site to another host.
        tracking = urlencode([(k, v) for k, v in pairs
                              if k.startswith("utm_") or k in ("gclid", "fbclid", "yclid")])
        if tracking:
            target += "?" + tracking
        self.set_header("Cache-Control", "public, max-age=300")
        self.redirect(PLATFORM_ORIGIN + target, status=308)

    def paused(self, language):
        title, message, link = PAUSE_COPY[language]
        home = PLATFORM_ORIGIN + ("/ru/" if language == "ru" else "/")
        self.set_status(404)
        self.set_header("Content-Type", "text/html; charset=utf-8")
        self.set_header("Cache-Control", "no-store")
        self.set_header("X-Robots-Tag", "noindex, follow")
        self.set_header("Referrer-Policy", "no-referrer")
        self.set_header("X-Content-Type-Options", "nosniff")
        self.finish(
            f'<!doctype html><html lang="{language}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>404 · {title} · SCENA</title>'
            '<style>body{background:#f8f5f2;color:#28222c;font:18px/1.5 system-ui;margin:0}'
            'main{max-width:29rem;margin:14vh auto;padding:1.5rem}small{letter-spacing:.12em}'
            'h1{font:normal clamp(2rem,8vw,3.3rem)/1.1 Georgia,serif;margin:1rem 0}'
            'a{display:inline-block;background:#392b40;color:white;border-radius:2rem;'
            'padding:.75rem 1.4rem;text-decoration:none;margin-top:.7rem}</style></head>'
            f'<body><main><small>SCENA.LIFE · 404</small><h1>{title}</h1><p>{message}</p>'
            f'<a href="{home}">{link} →</a></main></body></html>'
        )


class LegacyPublicRedirect(RequestHandler):
    def get(self):
        # request.uri retains path, query ordering, encoding and language.
        # The origin is a constant, never a forwarded Host or user parameter.
        self.set_header("Cache-Control", "public, max-age=300")
        target = self.request.uri
        if self.request.path == '/' and self.request.query:
            from scena_urls import public_path
            target = public_path(dict(parse_qsl(self.request.query, keep_blank_values=True)))
        self.redirect(PUBLIC_ORIGIN + target, status=308)

    def head(self):
        self.get()


def with_legacy_redirects(application):
    from .tenants import TenantDocument, tenant_hosts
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
    await asyncio.Event().wait()
