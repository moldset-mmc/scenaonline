"""Localized, fixed destinations. Never derive a URL from an imported card."""
from .platform import replace_once as once

HELPERS = """
function makerHome(lang) {
  return "https://scena.life/" + (lang==="ru" ? "ru/" : lang==="en" ? "en/" : "");
}
function makerInvite(lang) {
  return (lang==="ru" ? "Создать свою визитку на " : lang==="en" ? "Create your card on " : "Creează-ți cartea de vizită pe ") + "SCENA.LIFE ↗";
}
"""
STYLE = """a.scena-maker,.scena-share a.scena-maker,.scena-device a.scena-maker{display:block;box-sizing:border-box;min-height:44px;text-align:center;text-decoration:none;color:inherit;opacity:.82;background:none;border:0;border-top:1px solid #bca9b93b;border-radius:0;padding:13px 4px;margin:12px auto 0;font:400 12px/1.5 Manrope,system-ui,sans-serif}
a.scena-maker:is(:hover,:focus-visible){text-decoration:underline;opacity:1}
.personal-card a.personal-card-brand[data-maker]{font-size:11px;font-weight:500;letter-spacing:.045em;opacity:.87}
.personal-card a.personal-card-brand[data-maker]:is(:hover,:focus-visible){opacity:1}"""

def integrate(markup, viewer=False):
    marker='function ScenaDeviceCard() {'
    markup=once(markup,marker,HELPERS+marker)
    # Exclude the landing-page demo, and old device records.
    test='e.makerVersion===1' if viewer else '!l'
    old='className:"personal-card-brand",href:"https://scena.life/"'
    if markup.count(old)!=2:
        raise RuntimeError("Review SCENA card face links")
    markup=markup.replace(old,'className:"personal-card-brand","data-maker":'+test+'?1:void 0,href:'+test+'?makerHome(s):"https://scena.life/"')
    markup=markup.replace('</head>','<style>'+STYLE+'</style></head>',1)
    if viewer:
        markup=once(markup,'    const { pdf, pdfLocale } = JSON.parse(raw);',
          '    if(JSON.parse(raw).draft?.makerVersion===1) restored.draft.makerVersion=1;\n    const { pdf, pdfLocale } = JSON.parse(raw);')
        markup=once(markup,'    saved && el("details", null,', '''    saved?.draft.makerVersion===1 && el("a",{className:"scena-maker",href:makerHome(locale)+"#anketa",rel:"noopener noreferrer",target:"_blank"},makerInvite(locale)),
    saved && el("details", null,''')
        return once(markup,'    contacts, name + " · SCENA.LIFE", description, locale);',
          '''    draft.makerVersion===1 ? [...contacts,{x:left-2,y:margin+16,width:72,height:19,href:makerHome(locale)}] : contacts, name + " · SCENA.LIFE", description, locale);''')
    markup=once(markup,'const { photo, ...portableDraft } = draft;',
        'const { photo, ...portableDraft } = draft; portableDraft.makerVersion=1;')
    markup=once(markup,"  const controls = '<div class=\"scena-share\">'",'''  const maker = '<a class="scena-maker" href="'+makerHome(locale)+'#anketa" rel="noopener noreferrer" target="_blank">'+makerInvite(locale)+'</a>';
  const controls = '<div class="scena-share">' ''')
    markup=once(markup,' + home +\n    \'</div><script',' + home + maker +\n    \'</div><script')
    markup=once(markup,"  const css = '<style>", "  const css = '<style>"+STYLE.replace('\n',''))
    return markup
