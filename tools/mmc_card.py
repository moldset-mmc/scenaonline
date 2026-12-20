"""Reproducible MMC bilingual HTML and attachment preflight. No network or mail calls.

Input is the two trusted HTML exports from SCENA.LIFE, with or without legacy
PDFs. Both crops must be identical. A change in the template, assets, link
targets or byte budget stops packaging. Never fall back to a full export.
"""
import argparse
import base64
import struct
from urllib.parse import unquote
import zlib
from hashlib import sha384
from hashlib import sha256
import json
from pathlib import Path
import re

MAX_BYTES = 300_000
DESTINATION = Path("public/tenants/mmc/index.html")
ATTACHMENT = "MMC-Auto-Center-Light.html"
PHOTO = re.compile(r'data:image/(?:jpeg|webp);base64,[A-Za-z0-9+/]+={0,2}')
PRODUCT = 'https://scena.life/mmc/'
CSS = """<style>
body{background:radial-gradient(ellipse at 50% 24%,#233042 0%,#10141d 48%,#0d1016 85%);padding:max(10px,env(safe-area-inset-top)) 16px max(20px,env(safe-area-inset-bottom));display:flex;justify-content:center;align-items:flex-start}
main{width:min(100%,374px);min-width:0;max-width:100%}
.mmc-top,.lg,.call,.scena-share{display:flex;align-items:center}
.mmc-top{justify-content:space-between;gap:8px;margin:0 0 10px}
.lg{border:1px solid #535969;padding:2px;border-radius:32px;background:#171a20}
.lg button{font:700 14px/1 Manrope,sans-serif;min-width:46px;min-height:44px;cursor:pointer;background:transparent;color:#eee9e7;border:0;border-radius:50px}
.lg button[aria-pressed=true]{background:#f4eae2;color:#1e2732}
.call{font:700 clamp(14px,4.1vw,18px)/1 Manrope,sans-serif;letter-spacing:.005em;gap:9px;min-height:46px;color:#fcf6f1;text-decoration:none;white-space:nowrap}
.call svg{width:22px;height:22px;stroke:#c6e49c;flex:none}
.call:hover,.to-scena:hover{text-decoration:underline}
.mmc-top :focus-visible,.scena-share :focus-visible,.to-scena:focus-visible{outline:3px solid #d5efaf;outline-offset:3px}
section[hidden]{display:none!important}
.scena-share{display:grid;grid-template-columns:1fr 1fr;gap:10px 8px;margin-top:12px}
.scena-share a{padding:12px 8px;font:700 14px/1.34 Manrope,sans-serif;display:flex;justify-content:center;align-items:center;min-height:48px}
.scena-share a.site{background:#f4eae2;color:#151821;border:1px solid #f4eae2}
.scena-share a:hover{box-shadow:0 0 0 2px #adb5c1}
.scena-share [role=status]{grid-column:1/-1;font-size:13px;line-height:1.5;color:#c6c3cb;margin:0 10px}
.to-scena{display:flex;justify-content:center;align-items:center;min-height:44px;margin-top:8px;font-size:13px;text-align:center;color:#ecdee9;text-underline-offset:4px}
.personal-card a.personal-card-brand{color:#fff;isolation:isolate;text-shadow:0 1px 3px #000c}
.personal-card-front .personal-card-top a.personal-card-brand:before{z-index:-1;content:"";position:absolute;inset:4px -8px;border-radius:14px;background:#12151de0;pointer-events:none}
.personal-card-front .personal-card-top a.personal-card-brand{position:relative}
.personal-card .scena-qr-open{font-family:Manrope,sans-serif}
@media(max-width:350px){body{padding-inline:10px}.lg button{min-width:44px}.call{gap:6px}.scena-share a{font-size:13px}}
@media(min-width:680px){body{padding-block:22px 30px}}
.phones{flex:1;min-width:0}
.phones a.call{min-height:44px;font-size:clamp(12px,3.55vw,15px);gap:7px;justify-content:space-between}
.phones a.call span{font-size:clamp(11px,3.0vw,13px);font-weight:600;margin-right:auto;color:#dfd5d6}
.phones a.call svg{width:16px;height:16px}
html[lang=ru] .phones [lang=ro],html[lang=ro] .phones [lang=ru]{display:none}
.phones a.call b{font-variant-numeric:tabular-nums}
.phones a.call:first-child{border-bottom:1px solid #ffffff20}
@media(max-width:388px){.phones a.call svg{display:none}.phones a.call{gap:2px}.mmc-top{gap:6px}}
@media(max-width:345px){.phones a.call{font-size:11.5px}.phones a.call span{font-size:10.5px}}
[data-html-save][hidden]{display:none!important}
.scena-share{grid-template-columns:2fr 3fr}
.scena-share [data-scena-send]{margin:0}
.scena-share [data-html-save]{grid-column:1/-1;border:0;padding:4px;color:#dfd6db;text-decoration:underline;text-underline-offset:4px;min-height:40px}
.scena-share [data-scena-note]{color:#ebdee1}
</style><style>/* Match 90deg of the 760ms cubic-bezier(.22,.75,.18,1) flip. */
.personal-card[data-turn=full] :is(.personal-card-front,.personal-card-back){
  visibility:visible;transition:visibility 0s linear 108ms;
}
.personal-card[data-turn=full] :is(.personal-card-front,.personal-card-back)[aria-hidden=true]{
  visibility:hidden;pointer-events:none;
}
.personal-card .scena-qr-select,
.personal-card .scena-qr-select option {
  color-scheme:light;background-color:#fff;color:#211923;-webkit-text-fill-color:#211923;
}</style>"""
BAR = """<div class="mmc-top">
<div class="phones"><a class="call" href="tel:+37379660440" dir="ltr"><svg aria-hidden="true" viewBox="0 0 24 24" stroke-width="1.9" stroke-linejoin="round" fill="none"><path d="M21 16v3.4a2 2 0 0 1-2.2 2C10.4 20.6 3.4 13.6 2.6 5.2a2 2 0 0 1 2-2.2H8a1.4 1.4 0 0 1 1.4 1.1l.8 3.4c.2.7-.1 1.4-.6 1.9l-1.5 1.3a13.7 13.7 0 0 0 5.2 5.2l1.3-1.5c.5-.5 1.2-.8 1.9-.6l3.4.8A1.4 1.4 0 0 1 21 16Z"/></svg><span lang="ru">Менеджер</span><span lang="ro">Manager</span><b>+373 79 660 440</b></a>
<a class="call" href="tel:+37379471947" dir="ltr"><svg aria-hidden="true" viewBox="0 0 24 24" stroke-width="1.9" stroke-linejoin="round" fill="none"><path d="M21 16v3.4a2 2 0 0 1-2.2 2C10.4 20.6 3.4 13.6 2.6 5.2a2 2 0 0 1 2-2.2H8a1.4 1.4 0 0 1 1.4 1.1l.8 3.4c.2.7-.1 1.4-.6 1.9l-1.5 1.3a13.7 13.7 0 0 0 5.2 5.2l1.3-1.5c.5-.5 1.2-.8 1.9-.6l3.4.8A1.4 1.4 0 0 1 21 16Z"/></svg><span lang="ru">Мастер, PDR</span><span lang="ro">Maistru, PDR</span><b>+373 79 471 947</b></a>
</div>
<div class="lg" role="group" aria-label="Язык"><button data-lang="ru" lang="ru" aria-pressed="true" aria-label="Русский" type="button">RU</button><button data-lang="ro" lang="ro" aria-pressed="false" aria-label="Română" type="button">RO</button></div>
</div>"""
SWITCH = """(()=>{
const languages=[...document.querySelectorAll('[data-lang]')];
const panels=[...document.querySelectorAll('[data-content]')];
const change=(lang,record=false)=>{
 const old=document.querySelector('section[data-content]:not([hidden])');
 const next=panels.find(x=>x.lang===lang);
 if(!next)return;
 document.documentElement.lang=lang;
 document.querySelector('.lg').setAttribute('aria-label',lang==='ru'?'Язык':'Limba');
 const source=old.querySelector('article'), target=next.querySelector('article');
 const copy={index:old.querySelector('select').selectedIndex,back:source.dataset.flipped==='true',paused:old.querySelector('[data-card-action=pause]').getAttribute('aria-pressed'),turn:source.dataset.turn};
 languages.forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.lang===lang)));
 panels.forEach(p=>p.hidden=p!==next);
 if(old!==next){
  const select=next.querySelector('select');select.selectedIndex=copy.index;select.dispatchEvent(new Event('change'));
  if(target.dataset.turn!==copy.turn)next.querySelector('.turn-switch').click();
  if(copy.paused!==next.querySelector('[data-card-action=pause]').getAttribute('aria-pressed'))next.querySelector('[data-card-action=pause]').click();
  if((target.dataset.flipped==='true')!==copy.back)next.querySelector(copy.back?'[data-card-action=contact]':'[data-card-action=front]').click();
  if(record)languages.find(b=>b.dataset.lang===lang).focus({preventScroll:true});
 }
 if(record){try{history.replaceState(null,'','#'+lang)}catch{}}
};
const read=()=>change((location.hash.slice(1)||new URLSearchParams(location.search).get('lang')||'ru').toLowerCase()==='ro'?'ro':'ru');
languages.forEach(b=>b.addEventListener('click',()=>change(b.dataset.lang,true)));
window.addEventListener('hashchange',read);
read();
})();"""


def require(check, message):
    if not check:
        raise ValueError(message)


def between(text, left, right):
    require(text.count(left) == 1, "Unexpected template marker: " + left)
    result, end, _ = text.split(left, 1)[1].partition(right)
    require(end, "Missing " + right)
    return result


def validate(data):
    require(0 < len(data) <= MAX_BYTES, "HTML exceeds 300000 bytes or is empty")
    s = data.decode("utf-8")
    require(s.startswith("<!doctype html>") and s.endswith("</html>"), "Expected a complete HTML file")
    require(not re.search(r"application\s*/\s*pdf|data-share-pdf|JVBERi0|%PDF-", s, re.I),
            "Inline PDF found")
    images = PHOTO.findall(s)
    require(len(images) == 1 and s.count("data-mmc-cover") == 2, "Expected one shared photograph")
    cover = base64.b64decode(images[0].split(",")[1], validate=True)
    require(cover.startswith((b"\xff\xd8\xff", b"RIFF", b"\x89PNG")), "Invalid cover")
    require(not re.search(r'<(?:script|img|iframe|link)\b[^>]*\b(?:href|src)="(?:https?:)?//', s, re.I),
            "External dependency in offline HTML")
    for lang in ("ru", "ro"):
        panel = between(s, '<section data-content="' + lang + '"', '</article>')
        for marker in ('data-card-action="contact"', 'data-card-action="front"',
                       'data-card-action="pause"', 'data-qr-select', 'data-turn="full"',
                       'href="https://www.mmc.md/?lang=ro"', 'href="tel:+37379660440"', 'MMC Auto Center'):
            require(marker in panel, lang + " missing " + marker)
        require(panel.count('data-qr-save=') == 6, "Expected six QR controls")
        for url in ('tel:+37379471947', '?lang=ro#booking', 'pdr?lang=ro#pdr-request','maps/dir/'):
            require(url in panel, "Missing MMC target: " + url)
        require(s.count('data-mmc-edition') == 2 and s.count('data-scena-pdf>') == 2
                and s.count('data-scena-send>') == 2, "Missing on-demand controls")
        require(s.count('data-lang="' + lang + '"') == 1, "Language switch is missing")
    return {"bytes": len(data), "sha256": sha256(data).hexdigest(),
            "cover_sha256": sha256(cover).hexdigest(), "embedded_pdfs": 0}


def qr_png(match):
    # One byte per QR module expands to eight 1-bit pixels at the original scale.
    # No rasterisation of the card. Preserve all modules and the quiet zone.
    svg = unquote(match[1])
    n = int(re.search(r'viewBox="0 0 (\d+) ', svg)[1])
    rows = [bytearray(b'\xff' * n) for _ in range(n)]
    segments = re.findall(r'M(\d+),(\d+)h(\d+)v1H(\d+)Z', svg)
    require(len(segments) > 20 and len(segments) == svg.count('M'), 'Unknown QR encoding')
    for start, y, width, last in segments:
        a, b, w = int(start), int(y), int(width)
        require(start == last and a+w<=n and b<n, 'Invalid QR run')
        rows[b][a:a+w] = bytes(w)
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I',zlib.crc32(kind+data))
    ihdr = struct.pack('>IIBBBBB',n*8,n*8,1,0,0,0,0)
    raw = b''.join((b'\0' + row)*8 for row in rows)
    png = b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',ihdr)+chunk(b'IDAT',zlib.compress(raw,9))+chunk(b'IEND',b'')
    return 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')


def panel_for(source, lang):
    require('<html lang="' + lang + '">' in source, "Wrong language order")
    root = 'https://scena.life/' + ('ru/' if lang == 'ru' else '')
    # Only take the visual card. Never merge the source export's sharing panel.
    body = between(source, "<body><main>", "</main>")
    article = between(body, '<article ', '</article>')
    article = '<article ' + article + '</article>'
    # Chromium varies attribute order after a flip in the editor.
    article = article.replace('class="personal-card-back" inert="" aria-hidden="true"',
                              'class="personal-card-back" aria-hidden="true" inert=""')
    article = article.replace('class="personal-card-brand" href="https://scena.life/"',
                              'class="personal-card-brand" href="' + root + '"')
    require(article.count('class="personal-card-brand" href="' + root + '"') == 2, "SCENA links")
    picker = re.findall(r'<select [^>]*id="([^"]+)"', article)
    require(len(picker) == 1, "Unexpected contact picker")
    article = article.replace(picker[0], 'mmc-qr-' + lang)
    article = article.replace('ссылку ↗','ссылку ↗&#65038;').replace('linkul ↗','linkul ↗&#65038;')
    article = re.sub(r'data:image/svg\+xml;charset=utf-8,([^"]+)',qr_png,article)
    photos = PHOTO.findall(article)
    require(len(photos) == 1, "Expected one photo per input")
    if lang == 'ro':
        article = article.replace('src="' + photos[0] + '"', 'data-mmc-cover')
    # Restoring the device card only needs the profile, not the PDF or a second photo.
    model = json.loads(between(body, '<script type="application/json" id="scena-card-data">', '</script>'))
    require(model.get("version") == 1 and model["draft"]["name"] == "MMC Auto Center", "Unexpected card")
    draft = model['draft']
    require('photo' not in draft, "Unexpected embedded portrait in draft")
    seed = json.dumps({"version": 1, "draft": draft}, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    backup = '<script type="application/json" id="scena-card-data' + ('-ro' if lang == 'ro' else '') + '">' + seed + '</script>'
    save, create = (('Скачать HTML','Создать свою визитку в SCENA.LIFE') if lang == 'ru'
                    else ('Descarcă HTML','Creează-ți cartea de vizită pe SCENA.LIFE'))
    buttons = between(body,'<div class="scena-share">','<p data-scena-note')
    require('data-scena-send' in buttons and 'data-scena-pdf' in buttons, 'Use the new SCENA HTML export')
    menu = ('<div class="scena-share" data-mmc-edition>' + buttons +
            '<p data-scena-note role="status" aria-live="polite"></p>'
            '<a data-html-save download="' + ATTACHMENT + '" href="' + PRODUCT + '">' + save + '</a></div>')
    footer = '<a class="to-scena" target="_blank" rel="noopener noreferrer" href="' + root + '">' + create + '</a>'
    hidden = ' hidden' if lang == 'ro' else ''
    panel = f'<section data-content="{lang}" lang="{lang}"{hidden}>' + article + menu + backup + footer + '</section>'
    scripts = re.findall(r'<script>(.*?)</script>', source, re.S)
    js = ';\n'.join(scripts)
    # Discard the legacy PDF handler, retain the independent per-contact handler.
    if 'const link = root.querySelector("[data-share-pdf]");' in js:
        start = js.index('  const status = root.querySelector("[role=status]");')
        end = js.index('  // A contact action sits', start)
        js = js[:start] + js[end:]
    require('data-share-contact' in js and 'data-card-action' in js, "Missing card interactions")
    js = js.replace('document.querySelector', 'panelEl.querySelector').replace('document.documentElement.lang', 'panelEl.lang')
    return panel, js, photos[0]


def compose(ru, ro):
    front, js, photo = panel_for(ru, 'ru')
    back, alt, second = panel_for(ro, 'ro')
    require(photo == second, "Cannot discard distinct language-specific portraits")
    # Only the pause and resume labels differ between localized handlers.
    for was, translated in [('Продолжить движение фото','Reia mișcarea fotografiei'),
                            ('Приостановить движение фото','Pune mișcarea fotografiei pe pauză'),
                            ('Пуск','Reia'), ('Пауза','Pauză')]:
        literal = '"' + was + '"'
        localized = '"' + translated + '"'
        require(js.count(literal) == alt.count(localized) == 1, 'Unexpected motion labels')
        choice = '(panelEl.lang === "ru" ? ' + literal + ' : ' + localized + ')'
        js = js.replace(literal, choice)
        alt = alt.replace(localized, choice)
    require(js == alt, "Language templates use different controls")
    header = ru.split('</head>', 1)[0]
    header = re.sub(r'<title>.*?</title>', '<title>MMC Auto Center · Chișinău · SCENA.LIFE</title>', header, count=1)
    # One local image and one set of event handlers, irrespective of language.
    init = """(()=>{
const cover=document.querySelector('.personal-card-art img[src]');
document.querySelector('img[data-mmc-cover]').src=cover.src;
for(const panelEl of document.querySelectorAll('section[data-content]')){
 const save=panelEl.querySelector('[data-html-save]');
 if(location.protocol==='file:'){
  save.remove();

 }else{
  save.href=location.pathname;
 }
"""
    resources = Path(__file__).resolve().parents[1]/'scena_web'
    directory = resources/'card_pdf'
    def sri(data):
        return base64.b64encode(sha384(data).digest()).decode()
    pdf = (directory/'mmc-v1.pdf').read_bytes()
    require(sha256(pdf).hexdigest() == '4c3abb9ee33abf28382e57691cc8743b85cf149e4e2883750546cc342a269d77', 'Wrong approved MMC PDF')
    actions = (directory/'actions.js').read_text('utf8').replace('__MMC_HASH__',sri(pdf)).encode()
    loader = (resources/'card_loader.js').read_text('utf8').strip().replace('__HASH__',sri(actions))
    header = header.replace('https://scena.life/card-pdf/v1.js;', 'https://scena.life/card-pdf/mmc-v1.js; connect-src https://scena.life/card-pdf/mmc-v1.pdf;')
    loader = loader.replace('/card-pdf/v1.js','/card-pdf/mmc-v1.js')
    return (header + CSS + '</head><body><main>' + BAR + front + back + '</main><script>' +
            init + js + '\n}\n})();\n' + SWITCH + '\n' + loader + '</script></body></html>').encode('utf-8')


def prepare(ru, ro, output):
    data = compose(ru.read_text(encoding='utf-8'), ro.read_text(encoding='utf-8'))
    info = validate(data)
    output.mkdir(parents=True, exist_ok=False)
    page = output / DESTINATION
    page.parent.mkdir(exist_ok=True, parents=True)
    page.write_bytes(data)
    (output / ATTACHMENT).write_bytes(data)
    (output / 'delivery.json').write_text(json.dumps({
        'page': str(DESTINATION), 'attachment': ATTACHMENT, **info
    }, indent=2) + '\n', encoding='utf-8')
    return check(output)


def check(folder):
    manifest = json.loads((folder / 'delivery.json').read_text(encoding='utf-8'))
    require(manifest.get('attachment') == ATTACHMENT and manifest.get('page') == str(DESTINATION), "Wrong file name")
    data = (folder / ATTACHMENT).read_bytes()
    info = validate(data)
    require(data == (folder / DESTINATION).read_bytes(), "Website and attachment differ")
    require(all(manifest.get(key) == value for key, value in info.items()), "Release changed")
    return info


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    build = modes.add_parser('build')
    for arg in ('ru', 'ro', 'output'):
        build.add_argument(arg, type=Path)
    modes.add_parser('check').add_argument('folder', type=Path)
    modes.add_parser('verify').add_argument('path', type=Path)
    args = parser.parse_args()
    if args.mode == 'build':
        result = prepare(args.ru, args.ro, args.output)
    elif args.mode == 'check':
        result = check(args.folder)
    else:
        result = validate(args.path.read_bytes())
    print(json.dumps(result))
