// Called only for the two SCENA Create card formats. Never inspect the cabinet.
function createModel(button) {
  const scope=button.closest('[data-scena-create]');
  const lang=document.querySelector('input.locale:checked')?.id || document.documentElement.lang;
  const label=(ru,ro,en)=>({ru,ro,en}[lang] || en);
  const contacts=[];
  function link(title,href,value) {
    if (!href || contacts.some(c=>c.href===href)) return;
    contacts.push({label:title,href,value:value||href.replace(/^https?:\/\/(?:www\.)?/,'').replace(/\/$/,'')});
  }
  const phoneLabel=label('Телефон','Telefon','Phone'),siteLabel=label('Сайт','Site web','Website');
  const model={lang,tagline:'',theme:'night',photoY:42,photoScale:1,contacts,brandURL:'https://scena.life/'};
  if (scope.scenaSource) {
    const p=scope.scenaSource;
    const read=k=>p[k]?.[lang]||'';
    const name=[read('first'),read('last')].filter(Boolean).join(' ');
    if (document.documentElement.dataset.theme==='light') model.theme='air';
    const tel=p.phone.replace(/[^\d+]/g,'');
    if (tel) link(phoneLabel,'tel:'+tel,p.phone);
    if (p.whatsapp&&tel) link('WhatsApp','https://wa.me/'+tel.replace(/\D/g,''),p.phone);
    if (p.email) link('Email','mailto:'+p.email,p.email);
    link(siteLabel,p.website);
    link('Instagram',p.instagram);
    link('Telegram',p.telegram);
    link('Facebook',p.facebook);
    link(label('Визитка','Carte de vizită','Business card'),p.public_url);
    link(label('Портфолио','Portofoliu','Portfolio'),p.portfolio);
    const address=[read('city'),p.street].filter(Boolean).join(', ');
    if (address) link(label('Маршрут','Traseu','Directions'),'https://www.google.com/maps/search/?api=1&query='+encodeURIComponent(address),address);
    return {...model,name,profession:read('profession'),city:read('city'),photo:p.photo};
  }
  const pick=s=>document.querySelector(s);
  const name=pick('.identity h2').textContent;
  const [profession,...place]=pick('.identity p').textContent.split(' · ');
  const tel=pick('.mc-reverse a.primary');
  const phone=tel.firstChild.textContent.trim();
  link(phoneLabel,tel.href,phone);
  link('WhatsApp',pick('.mc-reverse a.message')?.href,phone);
  link(siteLabel,pick('link[rel=canonical]')?.href);
  if(pick('#light:checked')) model.theme='air';
  return {...model,name,profession,city:place.join(' · '),photo:pick('.hero>img').src};
}
