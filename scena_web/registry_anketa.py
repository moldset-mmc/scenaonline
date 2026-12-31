"""Numbered issuance for SCENA's public editor. No remote calls here."""
from functools import lru_cache
import re
from pathlib import Path
from .platform import replace_once as once
from .pdf_tools import digest, module, MODULE

ASSET=MODULE.replace('/v1.js','/registry-v1.js')


@lru_cache(maxsize=1)
def numbered_module():
    # Pin a new asset. Never change the original v1 or the MMC module.
    s = module().decode()
    s = once(s, " const foot='SCENA.LIFE'", r"""
 const mark=input.registryStamp;
 if(typeof mark!=='string'||!/^SC-\d{6,19} v[1-9]\d{0,15}$/.test(mark))throw Error('registry');
 text(180-width(mark,10,1)/2,y+22,mark,10,1,sub);
 y+=16;
 const foot='SCENA.LIFE'""")
    s = once(s, '    for (const c of m.contacts)', '''
    m.registryStamp=document.querySelector("[data-sc-number]")?.textContent;
    for (const c of m.contacts)''')
    return s.encode()


def device(s):
    # Ignore display-only numbers in authorization. Preserve them on re-import
    # for the viewer's existing offline PDF engine, including a locale switch.
    s = once(s,'    const { pdf, pdfLocale } = JSON.parse(raw);',r'''
    const { pdf, pdfLocale, draft } = JSON.parse(raw);
    if (typeof draft?.registryStamp==="string" && /^SC-\d{6,19} v[1-9]\d{0,15}$/.test(draft.registryStamp))
      restored.draft.registryStamp=draft.registryStamp;''')
    s = once(s,'const hintLines = lines(shareHint,','const hintLines = lines((draft.registryStamp ? draft.registryStamp+" · " : "")+shareHint,')
    return s


def copy(s):
    # Match literals, including the source bundle's escaped translations.
    text = {
      'Без регистрации. Понадобится только имя.':'Начните с имени. Для скачивания подтвердите почту.',
      'Так мы знакомим вас с SCENA.LIFE. Регистрация и покупка не нужны.':'Начните бесплатно. Для скачивания подтвердите почту.',
      'Fără înregistrare. Ai nevoie doar de nume.':'Începe cu numele. Confirmă adresa de e-mail pentru descărcare.',
      'Așa îți facem cunoștință cu SCENA.LIFE. Nu trebuie să te înregistrezi sau să cumperi ceva.':'Începe gratuit. Pentru descărcare, confirmă adresa de e-mail.',
      'No account required. Start with your name.':'Start with your name. Confirm your email before downloading.',
      'This is how you can try SCENA.LIFE. No registration or purchase required.':'Start for free. Confirm your email before downloading.',
      'Бесплатно · Без регистрации':'Бесплатно · С подтверждением почты',
      'Gratuit · Fără înregistrare':'Gratuit · Cu e-mail confirmat',
      'Free · No account needed':'Free · Email confirmation',
    }
    def item(raw):
        if len(raw)>500:
            return raw
        plain = re.sub(r'\\(?:u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2}))',lambda m: chr(int(m[1] or m[2],16)),raw)
        return text.get(plain,raw)
    s='"'.join(item(part) for part in s.split('"'))
    return s.replace('бесплатно, без регистрации.', 'бесплатно. Для скачивания подтвердите почту.').replace(
        'personală, fără înregistrare.', 'personală. Pentru descărcare, confirmă adresa de e-mail.').replace(
        'QR code. No account required.', 'QR code. Confirm your email before downloading.')


@lru_cache(maxsize=5)
def apply(page, viewer=False):
    s=page.decode()
    if viewer:
        return device(s).encode()
    s=copy(s)
    # Only the editor may reach the five issuance endpoints. Exported copies
    # and the device viewer have their own, unchanged connect-src directives.
    s=once(s,"connect-src 'self';", "connect-src 'self' https://create.scena.life/cabinet/anketa/;")
    s=s.replace(MODULE,ASSET).replace(digest(module()),digest(numbered_module()))
    i=s.index('className:"journey-footer"')
    j=s.index('children:u(',i)
    k=s.index('}),L?',j)
    s=once(s,s[j:k],'children:registryLabels[l][0]')
    s=once(s,'editorCopy(l,3).download)', 'editorCopy(l,3).download+" "+registryLabels[l][1])')
    start=s.index("function draftConflict(locale) {")
    end=s.index("function watchSceneDraft(",start)
    s=once(s,s[start:end],"function draftConflict(locale) {return registryWords[locale][13]}\n")
    script=Path(__file__).with_suffix('.js').read_text('utf8')
    s=once(s,'function openSceneDraft() {',script+'\nfunction openSceneDraft() {')
    s=once(s,'  return {raw, initial:', '''  let work;
  try { const x=JSON.parse(raw)?.registryWork; if (value && registryUuid.test(x)) work=x; } catch {}
  return {raw, work, initial:''')
    s=once(s,'? Ox(draft, step, completed.filter(', '? registrySlot(slot, draft, step, completed.filter(')
    s=once(s,'    slot.raw = null;', '    slot.raw = null; slot.work=null; registryClient.forget();')
    s=once(s,'<p class="local-note">${footnote}</p>', '''<p class="local-note"><strong data-sc-number>${draft.registryStamp}</strong> · ${footnote}</p>''')
    s=once(s,'async function Fe(U){if(!(k||!je.current)){v(!0),b("");try{',
           'async function Fe(U,home=false){if(!(k||draftSlot.issuing||!je.current)){v(!0),b("");try{Re();')
    s=once(s,'ee=U==="pdf"?await scenaCardPdf(r,l):await sceneLightHtml(je.current,r,l);Kx(ee,Q)',
           'issued=await registeredExport(je.current,r,l,U,draftSlot),ee=issued.blob;'
           'const deviceDraft={...r,makerVersion:1,registryStamp:issued.stamp};'
           'if(home){if(!scenaRememberDevice(deviceDraft))throw Error("device");'
           'location.assign(scenaDevicePath(l));return}Kx(ee,Q)')
    s=once(s,'scenaRememberDevice(r),b({key:','scenaRememberDevice(deviceDraft),b({key:')
    s=once(s,'Q instanceof SceneExportLimit?sceneLimitMessage(l):Q instanceof Error&&Nl(Q.message)?Q.message:',
          'Q instanceof SceneExportLimit?sceneLimitMessage(l):registryMessage(l,Q)??')
    s=once(s,'ve.createElement("a",{className:"journey-text-button",href:scenaDevicePath(l),onClick:()=>scenaRememberDevice(r)}',
           've.createElement("button",{type:"button",className:"journey-text-button",disabled:k,onClick:()=>void Fe("pdf",true)}')
    return s.encode()
