"""Preview-only HTTP harness for legacy redirects. No database or storage."""
import asyncio
import os
import re

from tornado.routing import Rule
from tornado.web import Application, RequestHandler

from scena_web.domain_redirect import LegacyAlias, PLATFORM_TARGETS, PublicReadMatcher

BRANCH = "preview/scena-5xx-http-20261214"


class Health(RequestHandler):
    def get(self):
        self.set_header("Cache-Control", "no-store")
        self.write({"status": "ok", "scope": "legacy-routing-only",
                    "commit": os.environ["VERCEL_GIT_COMMIT_SHA"]})


async def serve():
    if os.getenv("VERCEL_ENV") != "preview" or os.getenv("VERCEL_GIT_COMMIT_REF") != BRANCH:
        raise SystemExit("Only allowed on the isolated routing preview branch")
    app = Application([(r"/healthz", Health)])
    # Only the two Vercel-generated preview hosts get the legacy public handler.
    hosts = {os.environ["VERCEL_URL"], os.getenv("VERCEL_BRANCH_URL")} - {None, ""}
    for host in hosts:
        app.add_handlers(re.escape(host), [
            Rule(PublicReadMatcher(PLATFORM_TARGETS), LegacyAlias),
        ])
    app.listen(int(os.getenv("PORT", "80")), address="0.0.0.0")
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(serve())
