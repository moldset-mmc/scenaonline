"""Presentation for / and /ru/ only, applied to the hash-checked platform export."""
from base64 import b64encode
import html
from pathlib import Path
import re

# Keep the existing full navigation to each locale for metadata, analytics and
# history. Transfer just the demo controls to the destination in this tab.
# No contact, form or image data is read or stored by this code.
_DEMO = """
const scenePhoto = document.querySelector("#root .scena-static img").src;
const demoKey = "scena.home.switch.v1";
function readDemoSwitch() {
  try {
    const raw = sessionStorage.getItem(demoKey);
    if (!raw) return;
    sessionStorage.removeItem(demoKey);
    const v = JSON.parse(raw);
    if (location.hash || v.to !== location.pathname ||
        !Number.isFinite(v.time) || Date.now() < v.time || Date.now() - v.time > 60000 ||
        !["air", "wine", "night"].includes(v.theme) ||
        typeof v.back !== "boolean" || typeof v.paused !== "boolean") return;
    return v;
  } catch { /* Storage may be disabled. Navigation still works. */ }
}
const homeDemo = readDemoSwitch() || {theme:"night", back:false, paused:false};
function rememberDemo(event, theme, back, paused) {
  const lang = event.target.closest(".language-switcher button[lang]")?.lang;
  if (lang !== "ro" && lang !== "ru") return;
  try {
    const to = lang === "ru" ? "/ru/" : "/";
    sessionStorage.setItem(demoKey, JSON.stringify({to, theme, back, paused, time:Date.now()}));
  } catch { /* Never block the language switch. */ }
}
"""


def _initial_view(locale, description, portrait):
    ru = locale == "ru"
    heading = "Всегда <em>на сцене.</em>" if ru else "Mereu <em>pe scenă.</em>"
    name = "MB Studio"
    switch = "Язык" if ru else "Limba"
    instruction = ("Включите JavaScript, чтобы создать свою image card." if ru else
                   "Activează JavaScript pentru a crea image card personală.")
    links = []
    for lang, url, label in (("ro", "/", "Română"), ("ru", "/ru/", "Русский")):
        active = ' aria-current="page"' if locale == lang else ''
        links.append(f'<a href="{url}" lang="{lang}" hreflang="{lang}" '
                     f'aria-label="{label}"{active}>{lang.upper()}</a>')
    return (
        '<div id="root"><div class="scena-static"><header><strong>SCENA.LIFE</strong>'
        f'<nav aria-label="{switch}">{"".join(links)}</nav></header>'
        f'<main><section><h1>{heading}</h1><p>{html.escape(description)}</p>'
        f'<noscript><small>{instruction}</small></noscript></section>'
        f'<figure><img width="800" height="1000" alt="" src="{portrait}">'
        f'<figcaption>{name}</figcaption></figure></main></div></div>'
    )


def render_home(markup, locale, description, replace_once, studio_image):
    """React replaces the styled initial content. Reuse the hero image in the demo."""
    photo = re.search(r'className:"showcase-figure".{1,800}?photo:"(data:image/webp;base64,[a-zA-Z0-9+/=]+)"', markup)
    if not photo:
        raise ValueError("Missing approved homepage portrait")
    # Read the authentic card once. The editor uses this image as a sample only.
    portrait = "data:image/webp;base64," + b64encode(
        Path(__file__).with_name("mb-card.webp").read_bytes()).decode("ascii")
    start = markup.rindex('draft:{...Xl,name:', 0, photo.start(1))
    end = markup.index('},demonstration:!0', photo.end(1))
    markup = replace_once(markup, markup[start:end], (
        'draft:{...Xl,name:"MB Studio",tagline:tx("Milana Borzova","Милана Борзова"),'
        'photo:scenePhoto,photoY:35,theme:u'
    ))
    # The larger, second photo loads lazily from SCENA and stays out of every draft.
    start = markup.index('h("a", {className: "stage-case scene-case-link"')
    end = markup.index(', arrow))))', start) + len(', arrow)))')
    markup = replace_once(markup, markup[start:end], _STUDIO_CASE.replace('__IMAGE__', studio_image))
    markup = markup.replace('</head>', '<style id="scena-polish">' + _CSS + '</style></head>', 1)
    markup = replace_once(
        markup,
        '<div id="root"></div><noscript>Activează JavaScript pentru a descoperi SCENA.LIFE și a crea image card personală.</noscript>',
        _initial_view(locale, description, portrait))
    # Insert inside the existing IIFE, without exporting any global helpers.
    prefix = '<script>"use strict";(()=>{'
    markup = replace_once(markup, prefix, prefix + _DEMO)
    # Change only the demonstration. The editor has its own card state.
    pairs = (
        ('function _r({draft:e,compact:', 'function _r({draft:e,onShowSide,compact:'),
        ('[i,c]=(0,Qa.useState)(!1)', '[i,c]=(0,Qa.useState)(l && homeDemo.back)'),
        ('function k(B){c(B),requestAnimationFrame',
         'function k(B){c(B);onShowSide?.(B);requestAnimationFrame'),
        ('[u,o]=(0,ve.useState)("night")',
         '[u,o]=(0,ve.useState)(homeDemo.theme),[backShown,showSide]=ve.useState(homeDemo.back)'),
        ('[S,b]=(0,ve.useState)(!1)', '[S,b]=(0,ve.useState)(homeDemo.paused)'),
        ('className:"scene-header",children:',
         'className:"scene-header",onClickCapture:event=>rememberDemo(event,u,backShown,S),children:'),
        ('demonstration:!0,motionPaused:S', 'demonstration:!0,onShowSide:showSide,motionPaused:S'),
        ('        h("p", {className: "stage-eyebrow"}, "SCENA.LIFE / image card"),', ''),
        ('tx("Mereu", "Всегда"), h("br"),', 'tx("Mereu ", "Всегда "),'),
        ('''h("p", {className: "stage-lead"}, tx(
          "Image card personală. Linkurile tale. Codul QR ales de tine.",
          "Личная image card. Ваши ссылки. QR на ваш выбор."))''',
         'h("p", {className: "stage-lead"},tx("Image card personală. ", "Личная image card. "),'
         'h("span",null,tx("Linkurile tale. Codul QR ales de tine.", "Ваши ссылки. QR на ваш выбор.")))'),
    )
    for old, new in pairs:
        markup = replace_once(markup, old, new)
    start = markup.index('(0,C.jsx)("figcaption"')
    end = markup.index(']}),(0,C.jsx)("div",{className:"showcase-styles"', start)
    caption = (
        'h("figcaption",null,h("span",{"aria-live":"polite","aria-atomic":"true"},backShown?'
        'tx("Apasă pe săgeată ca să revii la poză","Нажмите на стрелку, чтобы вернуть фото"):'
        'tx("Atinge poza ca să întorci cardul","Коснитесь фото, чтобы перевернуть карту")),'
        'h("a",{className:"studio-card-link",target:"_blank",rel:"noopener noreferrer",'
        'href:studioCardUrl(tx("ro","ru"))},studioCardLabel(tx("ro","ru")),arrow))'
    )
    return markup[:start] + caption + markup[end:]


_STUDIO_CASE = """
        h("a", {className: "stage-case scene-case-link", href: tx("https://mbstudio.scena.life/ro/", "https://mbstudio.scena.life/ru/"), target: "_blank", rel: "noopener noreferrer"},
          h("img", {src: r === "cover" && location.hash !== "#anketa" ? "__IMAGE__" : undefined,
            width: 1122, height: 1402, loading: "lazy", decoding: "async",
            onError: e => {if(e.currentTarget.src !== scenePhoto) e.currentTarget.src = scenePhoto;},
            alt: ""}),
          h("div", null,
            h("span", {className: "stage-case-label"}, tx("Site creat pe SCENA.LIFE", "Сайт на SCENA.LIFE")),
            h("h3", null, "MB Studio"),
            h("p", null, tx("Milana Borzova, Chișinău", "Милана Борзова, Кишинёв")),
            h("span", {className: "stage-case-action"}, tx("Vezi site-ul", "Открыть сайт"), arrow)))
""".strip()


# Inline for the existing single-document delivery and its restrictive CSP.
_CSS = r"""
/* SCENA.LIFE / home only */
.scene-home .showcase-figure .studio-card-link{
  display:flex;align-items:center;justify-content:center;min-height:44px;
  gap:6px;font-weight:600;color:#ffccdd;text-underline-offset:4px;
}
.scene-home .studio-card-link svg{width:16px;height:16px;flex:none;transform:rotate(-45deg)}
.scene-home .studio-card-link:hover{text-decoration:underline}
.scene-home .studio-card-link:focus-visible{outline:2px solid currentColor;outline-offset:2px}
.scene-home .stage-case img{object-position:50% 18%}
.scene-home .stage-case h3{font-size:clamp(25px,6vw,36px);letter-spacing:-.035em}
.scene-home .stage-case .stage-case-label{font-size:11px;letter-spacing:.06em}
.scene-home .stage-case .stage-case-action{gap:6px;font-size:15px}
.scene-home .stage-case .stage-case-action svg{flex:none}
@media(max-width:400px){
 .scene-home .stage-case{grid-template-columns:38% minmax(0,1fr);gap:14px}
 .scene-home .stage-case>div{padding:16px 12px 16px 0}
 .scene-home .stage-case p{margin-bottom:16px}
}
.scene-home .scene-header .scene-logo {letter-spacing:-.055em;min-height:44px;display:inline-flex;align-items:center}
.scene-home .scene-header .scene-logo span {align-self:center;transform:translateY(-.28em)}
.scene-home .scene-header .language-switcher button,.scene-home .scene-share[data-slot=button] {min-width:44px;min-height:44px}
.scene-home .stage-hero .stage-eyebrow{display:none}
.scene-home .stage-intro h1{letter-spacing:-.038em;line-height:1.02;font-size:clamp(64px,7.5vw,96px)}
.scene-home .stage-intro h1 em{color:#ffc4d9}
.scene-home .stage-lead{max-width:38ch;text-wrap:balance;line-height:1.5;font-size:clamp(17px,1.5vw,20px)}
.scene-home .stage-create .cover-primary[data-slot=button]{font-size:16px;letter-spacing:0;transition:background-color .18s,box-shadow .18s}
.scene-home .stage-create .cover-primary svg{width:20px;height:20px}
.scene-home .stage-create .stage-free,.scene-home .stage-card-scene .showcase-figure figcaption{font-size:14px;line-height:1.45;color:#ffecf4;max-width:100%;text-wrap:balance}
.scene-home .stage-card-scene .showcase-figure{gap:18px}
.scene-home .stage-card-scene .showcase-styles button{font-size:14px;font-weight:550;min-height:44px}
.scene-home .stage-card-scene .showcase-styles button[aria-pressed=false]{color:#fff4f9}
.scene-home .stage-card-scene .scene-motion[data-slot=button]{font-size:14px;color:#ffecf4}
.scene-home .stage-card-scene .personal-card-motion{display:none}
.scene-home .stage-card-scene .scene-motion:disabled{opacity:.85}
.scene-home .stage-card-scene .personal-card-front .personal-card-top{background:linear-gradient(#0c031080,transparent)}
.scene-home .stage-card-scene .personal-card-front .personal-card-brand{font-size:12px;text-shadow:0 1px 3px #13071a}
.scene-home .stage-card-scene .personal-card-brand{letter-spacing:0}
.scene-home .stage-card-scene .showcase-object{transform:rotate(2deg);animation:none}
.scene-home .stage-card-scene .showcase-object:focus-within{transform:none}
.scene-home .stage-card-scene .personal-card-tagline {color:var(--card-ink)}
.scene-home .stage-card-scene .personal-card-signature{color:var(--card-ink)}
.scene-home .stage-card-scene .personal-card h3{letter-spacing:-.025em}
.scene-home .stage-create,.scene-home .stage-intro{animation:none}
.scene-home .stage-card-scene .showcase-figure figcaption{min-height:1.45em}
.scene-home .stage-card-scene .showcase-styles{background:#2a0a1baa}
.scene-home .stage-card-scene .showcase-styles button>span{outline-color:#dba6ba}
.scene-home .stage-hero a:focus-visible,.scene-home .stage-hero button:focus-visible,.scene-home .scene-header :focus-visible{outline:3px solid #fff;outline-offset:3px;box-shadow:0 0 0 3px #351329}
.scene-home .stage-card-scene .personal-card :focus-visible{outline:2px solid var(--card-ink);outline-offset:-3px;box-shadow:none}
.scene-home .stage-card-scene .personal-card-front .personal-card-brand:focus-visible{outline-color:white}
.scene-home .stage-hero .stage-orbit{opacity:.65}
.scene-home .stage-hero .stage-beam{opacity:.22}
.scene-home .stage-hero .stage-word{opacity:.62}
.scene-home .stage-hero .stage-create{gap:10px}
.scene-home .stage-card-scene .personal-card-contact button{font-weight:550}
.scene-home .stage-card-scene .personal-card-back-copy p{color:var(--card-ink)}
@media(min-width:761px){
 .scene-home .stage-card-scene .scene-showcase{gap:10px}
 .scene-home .stage-hero {column-gap:clamp(30px,6vw,96px);padding-inline:max(5vw,calc((100% - 1180px)/2));padding-block:36px 30px}
 .scene-home .stage-hero .stage-intro h1 em{display:block}
 .scene-home .stage-hero .stage-intro br{display:none}
 .scene-home .stage-card-scene .showcase-object{width:min(350px,32vw,calc((100svh - 328px)/1.4));min-width:250px}
 .scene-home .stage-card-scene .personal-card-back-copy p{font-size:14px}
 .scene-home .stage-card-scene .personal-card-back-copy{padding:20px}
 .scene-home .stage-card-scene .personal-card-back-copy .personal-card-back-label{margin:14px 0 10px}
 .scene-home .stage-card-scene .personal-card-back-copy a{min-height:46px;padding-block:10px;margin-top:14px}
}
@media(min-width:761px) and (max-height:780px){
 .scene-home .stage-hero{padding-block:20px}
 .scene-home .stage-card-scene .showcase-figure{gap:14px}
 .scene-home .stage-card-scene .scene-showcase{gap:6px}
 .scene-home .stage-card-scene .showcase-object{width:clamp(254px,calc((100svh - 304px)/1.4),325px)}
 .scene-home .stage-hero .stage-intro h1{font-size:clamp(60px,7.3vw,86px)}
}
@media(max-width:760px){
 .scene-home .stage-hero{grid-template-areas:"intro" "create" "card";gap:18px;padding:26px 18px 24px;align-content:center}
 .scene-home .stage-hero .stage-intro h1{font-size:clamp(31px,10.65vw,59px);line-height:1.12;text-wrap:balance}
 .scene-home .stage-hero .stage-intro h1 em{display:inline}
 .scene-home .stage-hero .stage-lead{font-size:15px;line-height:1.45;max-width:34ch;margin:10px auto 0}
 .scene-home .stage-hero .stage-create{max-width:344px;gap:7px;margin:0 auto 4px}
 .scene-home .stage-create .cover-primary[data-slot=button]{font-size:16px;min-height:52px;padding:13px 20px}
 .scene-home .stage-create .stage-free,.scene-home .stage-card-scene .showcase-figure figcaption{font-size:13px;line-height:1.4}
 .scene-home .stage-card-scene .showcase-object{width:clamp(222px,min(62vw,30svh),294px);max-width:94%}
 .scene-home .stage-card-scene .personal-card-contact{font-size:13px;margin:0 16px 10px;padding-top:5px}
 .scene-home .stage-card-scene .personal-card-contact button{gap:7px}
 .scene-home .stage-card-scene .personal-card-copy{padding:14px 16px 11px}
 .scene-home .stage-card-scene .personal-card-tagline{font-size:12px;line-height:1.4}
 .scene-home .stage-card-scene .personal-card h3{margin:0 0 6px;font-size:clamp(23px,10.6cqw,31px)}
 .scene-home .stage-card-scene .personal-card-signature{font-size:11px;bottom:10px}
 .scene-home .stage-card-scene .personal-card-back-copy p{font-size:12.5px;line-height:1.42}
 .scene-home .stage-card-scene .personal-card-back-copy .personal-card-back-label{margin:10px 0 8px}
 .scene-home .stage-card-scene .personal-card-back-copy a{font-size:13px}
 .scene-home .stage-card-scene .personal-card-top{padding:6px 14px}
 .scene-home .stage-card-scene .personal-card-back{padding:48px 0 28px}
 .scene-home .stage-card-scene .scene-showcase{display:flex;flex-flow:row wrap;align-items:center;justify-content:center;gap:10px 8px}
 .scene-home .stage-card-scene .showcase-figure {width:100%;gap:13px;min-width:0}
 .scene-home .stage-card-scene .showcase-styles{max-width:100%}
 .scene-home .stage-card-scene .showcase-styles button{font-size:13px;padding-inline:10px;gap:6px}
 .scene-home .stage-card-scene .scene-motion[data-slot=button]{position:static;flex:none;min-height:48px;width:48px;background:#2a0a1b8c}
 .scene-home .stage-card-scene .scene-motion[data-slot=button] svg {width:18px;height:18px}
 .scene-home .scene-header{padding-inline:16px}
}
@media(max-width:374px){
 .scene-home .stage-hero{padding-inline:12px}
 .scene-home .stage-card-scene .showcase-styles button{font-size:12px;padding-inline:7px}
 .scene-home .scene-header{gap:5px;padding-inline:10px}
 .scene-home .scene-header .scene-logo{font-size:19px}
}
@media(max-width:760px) and (max-height:740px){
 .scene-home .stage-hero{padding-block:15px 20px;gap:13px;align-content:start}
 .scene-home .stage-hero .stage-lead{font-size:14px;margin-top:7px}
 .scene-home .stage-hero .stage-create{gap:5px;margin-bottom:1px}
 .scene-home .stage-card-scene .showcase-figure{gap:10px}
 .scene-home .stage-card-scene .showcase-object{width:222px}
}
@media(prefers-reduced-motion:reduce){.scene-home .stage-card-scene .personal-card-flipper,.scene-home .stage-card-scene .personal-card-art img{transition:none!important;animation:none!important}}
.scene-home .stage-intro .stage-lead span{display:block}
.scene-home .stage-intro .stage-lead{max-width:none}
.scene-home .stage-card-scene .personal-card[data-theme=night] .personal-card-wash{background:linear-gradient(#130c1712,transparent 30%,#181b2440 44%,#181b24db 65%,#181b24 86%)}
.scene-home .stage-card-scene .personal-card[data-theme=air] .personal-card-wash{background:linear-gradient(#180b1740,transparent 30%,#f0e7df36 43%,#f0e7dfef 64%,#f0e7df 75%)}
.scene-home .stage-card-scene .personal-card[data-theme=wine] .personal-card-wash{background:linear-gradient(#180b1722,transparent 31%,#65283d44 43%,#65283dec 64%,#65283d 75%)}
@media(max-width:760px) and (max-height:696px){
 .scene-home .stage-card-scene .showcase-object{width:clamp(207px,calc((100svh - 382px) / 1.4),218px)}
 .scene-home .stage-card-scene .personal-card-back-copy {padding:10px 14px}
 .scene-home .stage-hero .stage-create{margin-bottom:0}
 .scene-home .stage-card-scene .scene-showcase{row-gap:6px}
 .scene-home .stage-card-scene .personal-card-contact button{gap:5px}
 .scene-home .stage-card-scene .personal-card-contact{font-size:12px}
}
@media(prefers-reduced-motion:reduce){.scene-home .stage-card-scene .scene-motion[data-slot=button]{display:none}}
.scena-static{color:#fff4f7;font:400 18px/1.6 Manrope,Arial,sans-serif;min-height:100svh;background:linear-gradient(122deg,#381326,#691634 54%,#a7194c)}
.scena-static header{display:flex;align-items:center;justify-content:space-between;min-height:72px;padding:10px max(5vw,calc((100vw - 1180px)/2));background:#181319}
.scena-static header strong{font-size:23px;letter-spacing:-.045em}.scena-static nav{display:flex;gap:4px}
.scena-static nav a{display:grid;place-items:center;min-height:44px;min-width:44px;font-size:14px;color:#fff3f7;text-decoration:underline;text-underline-offset:.3em}
.scena-static nav a[aria-current=page]{background:#ffd0e1;color:#31141f;border-radius:50%;text-decoration:none}
.scena-static main{max-width:1180px;width:90%;margin:auto;min-height:calc(100svh - 72px);padding:7vh 0;display:flex;align-items:center;justify-content:space-between;gap:40px}
.scena-static h1{color:#fff6fa;font:400 clamp(54px,7.5vw,96px)/1.04 Georgia,serif;letter-spacing:-.038em;margin:0 0 26px}
.scena-static em{color:#ffc4d9;display:block}
.scena-static p{max-width:43ch;margin:0 0 20px;text-wrap:pretty}
.scena-static figure{margin:0 auto;flex:none;width:min(32vw,335px);position:relative;border-radius:18px;overflow:hidden;transform:rotate(2deg);box-shadow:12px 28px 50px #2b0a204d}
.scena-static figure img{display:block;width:100%;height:auto;aspect-ratio:5/7;object-fit:cover}
.scena-static figcaption{position:absolute;inset:auto 0 0;padding:34% 8% 9%;background:linear-gradient(transparent,#181b24 75%);font-size:1.48em}
.scena-static small{display:block;max-width:48ch;color:#ffdfec;font-size:15px;line-height:1.55;padding-top:18px;border-top:1px solid #ffc8db80}
@media(max-width:760px){.scena-static main{flex-direction:column;justify-content:center;text-align:center;gap:26px;padding:32px 0}.scena-static h1{font-size:10.65vw;margin-bottom:16px}.scena-static em{display:inline}.scena-static p{font-size:16px;text-wrap:balance}.scena-static figure{width:min(60vw,270px)}.scena-static header{min-height:64px}.scena-static small{font-size:14px}}
"""
