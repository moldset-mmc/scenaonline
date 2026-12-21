"""Frozen, read-only card tools. The input portrait and card fields stay on the device."""
from functools import lru_cache
from hashlib import sha384
from base64 import b64encode
from pathlib import Path

from tornado.web import RequestHandler

DIR = Path(__file__).with_name('card_pdf')
MODULE = 'https://scena.life/card-pdf/v1.js'
MMC = 'https://scena.life/card-pdf/mmc-v1.pdf'


def digest(data):
    return b64encode(sha384(data).digest()).decode('ascii')


@lru_cache(maxsize=2)
def module(mmc=False):
    # v1 must remain immutable. For future revisions add a new URL and keep this one.
    names = ('actions.js',) if mmc else ('engine.js', 'adapter.js', 'actions.js')
    js = b';\n'.join((DIR / name).read_bytes() for name in names)
    if mmc:
        return js.replace(b'__MMC_HASH__', digest((DIR / 'mmc-v1.pdf').read_bytes()).encode('ascii'))
    start = js.index(b'    if (box.hasAttribute("data-mmc-edition"))')
    return js[:start] + js[js.index(b'    const m=box.hasAttribute("data-scena-create")',start):]


def loader():
    return (DIR.parent / 'card_loader.js').read_text('utf8').replace('__HASH__', digest(module())).strip()


def integrate(markup, once):
    # Keep the portable QR handler intact. Only include its styles and handlers
    # when the card has contacts. Omit editor-only form controls in both cases.
    start = markup.index('async function scenaCardPdf(draft,')
    end = markup.index('function scenaCardPdfName(', start)
    editor = (DIR / 'editor.js').read_text('utf8').replace('__HASH__', digest(module()))
    markup = once(markup, markup[start:end], editor+'\n')
    markup = once(markup, "script-src 'unsafe-inline'; style-src",
                  "script-src 'unsafe-inline' "+MODULE+"; style-src")
    markup = once(markup, '  const controls = \'<div class="scena-share">\' + \'<p role="status"',
                  '  const controls = \'<div class="scena-share">\' + scenaPdfButtons(locale) + \'<p data-scena-note role="status"')
    css = (DIR / 'controls.css').read_text('utf8').replace('\n','')
    markup = once(markup, '  const css = \'<style>.scena-share{', "  const css = '<style>"+css+'.scena-share{')
    markup = once(markup, '  html = html.replace("</head>", `<style>${SCENA_QR_CSS}</style></head>`);',
        """  html = html.replace("script-src 'unsafe-inline';", "script-src 'unsafe-inline' """+MODULE+""";");
  const qrCss = SCENA_QR_CSS.slice(SCENA_QR_CSS.indexOf(".personal-card[data-has-qr=true]"))
      .replace(/\\.journey-qr-intro[^}]*}/g, "");
  if(sourceSelect) html = html.replace("</head>", `<style>${qrCss}</style></head>`);""")
    markup = once(markup, 'const script = `const scenaSaveQr =', 'const script = sourceSelect ? `const scenaSaveQr =')
    markup = once(markup, '(${scenaOfflineShare.toString()})();`;',
                  '(${scenaOfflineShare.toString()})();` : "";')
    # Insert the listener only on HTML export. This script has no dependence on editor globals.
    markup = once(markup, 'return html.replace("</body>", `<script>${script.replace',
                  'return html.replace("</body>", `<script data-pdf-loader>'+loader()+'</script><script>${script.replace'.replace('</script>',r'<\/script>'))
    # Run-length encode black modules. No image resampling. QR stays vector.
    start = markup.index('  for (let y = 0; y < qr.size; y++)', markup.index('function scenaQrSvg('))
    stop = markup.index('  return `<svg',start)
    markup = once(markup,markup[start:stop],"""  for (let y=0;y<qr.size;y++) for (let x=0;x<qr.size;) {
    if (!qr.getModule(x,y)) { x++; continue; }
    const start=x;
    while (x<qr.size && qr.getModule(x,y)) x++;
    paths.push(`M${start+4},${y+4}h${x-start}v1H${start+4}Z`);
  }
""")
    return markup


class PdfAsset(RequestHandler):
    def get(self, filename):
        self.set_header('X-Content-Type-Options','nosniff')
        self.set_header('X-Robots-Tag','noindex, nofollow')
        self.set_header('Referrer-Policy','no-referrer')
        self.set_header('Access-Control-Allow-Origin','*')
        self.set_header('Cache-Control','public, max-age=86400')
        if filename in ('mmc-v1.js','v1.js'):
            self.set_header('Content-Type','application/javascript; charset=utf-8')
            self.finish(module(filename == 'mmc-v1.js'))
        elif filename == 'registry-v1.js':
            from .registry_anketa import numbered_module
            self.set_header('Content-Type', 'application/javascript; charset=utf-8')
            self.finish(numbered_module())
        elif filename == 'mmc-v1.pdf':
            self.set_header('Content-Type','application/pdf')
            self.set_header('Content-Disposition','attachment; filename="MMC-Programare.pdf"')
            self.finish((DIR / filename).read_bytes())
        else:
            self.set_status(404)
            self.finish()

    def head(self, filename):
        self.get(filename)


def pdf_routes():
    return [(r'/card-pdf/(v1\.js|registry-v1\.js|mmc-v1\.js|mmc-v1\.pdf)', PdfAsset)]
