// Downloads share the same frozen module and the same contact validation as the editor.
// The generator never runs during export to HTML.
let sceneModule;
async function scenaCardPdf(draft, locale="ro") {
  if (!globalThis.scenaRenderPDF) {
    sceneModule ||= new Promise((ok,no)=>{
      const el=document.createElement("script");
      el.src="https://scena.life/card-pdf/v1.js";
      el.crossOrigin="anonymous";
      el.integrity="sha384-__HASH__";
      el.referrerPolicy="no-referrer";
      el.onload=ok;
      el.onerror=()=>{ el.remove();no(Error("PDF")) };
      document.head.append(el);
    }).catch(error=>{sceneModule=null;throw error});
    await sceneModule;
  }
  return globalThis.scenaRenderPDF({...draft,profession:_t(draft,locale),lang:locale,
    brandURL:"https://scena.life/"+({ru:"ru/",en:"en/"}[locale]||""),
    contacts:scenaValidContacts(draft).map(c=>({...c,label:c.label.trim()||scenaContactLabel(c.type,locale)}))});
}
function scenaPdfButtons(locale) {
  const send=locale==="ru"?"Поделиться":locale==="en"?"Share":"Distribuie";
  return '<button type="button" data-scena-pdf>PDF ↓</button><button type="button" data-scena-send>'+
    '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M12 15V2m-5 5 5-5 5 5M7 10H4v11h16V10h-3"/></svg>'+send+'</button>';
}
