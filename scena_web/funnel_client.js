/* SCENA campaign pilot. Only the server-selected public pages load this file.
 * No tags, attribution identifiers or application events before explicit consent.
 * No form values, raw URLs, click IDs, photos or customer information in telemetry.
 */
(() => {
  'use strict';
  if (window.scenaFunnel || !/^\/(?:ru\/|en\/|newcard\/?)?$/.test(location.pathname) ||
      !/^https?:$/.test(location.protocol) || window.__SCENA_PREVIEW__) return;
  const route = location.pathname.startsWith('/newcard') ? 'newcard' : 'home';
  const lang = () => location.pathname === '/en/' ? 'en' :
    (location.pathname === '/ru/' || route === 'newcard' ? 'ru' : 'ro');
  const choiceKey = 'scena.metrics.choice.v1', touchKey = 'scena.metrics.touch.v1',
        sessionKey = 'scena.metrics.session.v1', lifetime = 30 * 86400000;
  const words = {
    ru: ['Аналитика', 'Разрешить аналитику на 30 дней?',
      'SCENA свяжет источник перехода и шаги создания визитки с заявкой и оплатой по случайному коду. Контакты, текст и фото в аналитику не передаются. Отказ не влияет на визитку.',
      'Разрешить', 'Отказаться', 'Отключить и очистить данные в браузере', 'Оставить включённой', 'Аналитика включена'],
    ro: ['Statistici', 'Permiți colectarea statisticilor timp de 30 de zile?',
      'Prin intermediul unui cod aleatoriu, SCENA va asocia sursa vizitei și etapele creării cărții de vizită cu cererea și plata. Datele de contact, textele și fotografiile nu intră în statistici. Poți crea cartea și dacă refuzi.',
      'Permit', 'Refuz', 'Dezactivează și șterge datele locale', 'Păstrează opțiunea', 'Statisticile sunt activate'],
    en: ['Analytics', 'Allow analytics for 30 days?',
      'SCENA will use a random ID to link your visit source and card creation steps to your request and payment. Analytics excludes contacts, form text and photos. You can still make a card if you decline.',
      'Allow', 'Decline', 'Turn off and clear local data', 'Keep enabled', 'Analytics is on']
  };
  const read = (key, tab = false) => {
    try { return JSON.parse((tab ? sessionStorage : localStorage).getItem(key)); }
    catch { return null; }
  };
  const write = (key, data, tab = false) => {
    try {
      const store = tab ? sessionStorage : localStorage;
      if (data === null) store.removeItem(key);
      else store.setItem(key, JSON.stringify(data));
      return true;
    } catch { return false; }
  };
  const cookie = seconds => {
    try {
      document.cookie = 'scena_metrics=' + (seconds ? '1' : '') + '; Path=/; Max-Age=' +
        seconds + '; SameSite=Lax; Secure';
    } catch { /* Cookie blocking must not affect the editor. */ }
  };
  const bounded = x => Number.isSafeInteger(x) && x > Date.now() && x <= Date.now() + lifetime;
  const uuid = () => crypto.randomUUID();
  const isID = s => typeof s === 'string' && /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(s);
  const slug = s => typeof s === 'string' && /^[a-z0-9_-]{1,60}$/.test(s) &&
    !/(?:\d[-_]*){7}/.test(s) ? s : '';
  const sources = ['instagram','tiktok','youtube','organic','card','other','direct','unknown'];
  function clean(t) {
    if (!t || !sources.includes(t.source)) return null;
    return {source:t.source, medium:slug(t.medium), campaign:slug(t.campaign),
      content:slug(t.content), term:slug(t.term)};
  }
  function incoming() {
    const params = new URLSearchParams(location.search), tags = {}, conflict = new Set();
    for (const [rawKey, value] of params) {
      const k = rawKey.toLowerCase();
      if (!/^utm_(source|medium|campaign|content|term)$/.test(k)) continue;
      const v = slug(value.toLowerCase());
      if (Object.hasOwn(tags,k) && tags[k] !== v) conflict.add(k);
      tags[k] = v;
    }
    let source = 'unknown', medium = '';
    if (Object.keys(tags).length) {
      if (!conflict.size && tags.utm_source) {
        const aliases = {ig:'instagram',tt:'tiktok',yt:'youtube',youtube_shorts:'youtube',
          instagram_reels:'instagram',business_card:'card',scena_card:'card'};
        const key = tags.utm_source;
        source = sources.includes(key) ? key : Object.hasOwn(aliases,key) ? aliases[key] : 'other';
        medium = tags.utm_medium || '';
      }
    } else {
      try {
        const host = document.referrer ? new URL(document.referrer).hostname.toLowerCase() : '';
        const matches = name => host === name || host.endsWith('.' + name);
        if (!host || host === location.hostname) { source = 'direct'; medium = 'none'; }
        else {
          if (matches('instagram.com')) source = 'instagram';
          else if (matches('tiktok.com')) source = 'tiktok';
          else if (matches('youtube.com') || matches('youtu.be')) source = 'youtube';
          else if (/(^|\.)(google|bing|yandex|duckduckgo)\.(com|md|ro|ru|co\.uk)$/.test(host)) source = 'organic';
          else source = 'other';
          medium = source === 'organic' ? 'organic' : source === 'other' ? 'referral' : 'organic_social';
        }
      } catch { /* Keep unknown distinct from a direct visit. */ }
    }
    return clean({source,medium,campaign:conflict.size?'':tags.utm_campaign,
      content:conflict.size?'':tags.utm_content,term:conflict.size?'':tags.utm_term});
  }

  const original = window.fetch;
  let choice = read(choiceKey), context = null, tab = null, persistent = false;
  let timer, expiryTimer, refreshFrame, observer, pending = [], history = [], lastAt = 0;
  const requests = new Set();
  const allowed = () => !!context && choice?.yes === true && bounded(choice.until);
  const safe = fn => { try { return fn(); } catch { /* Analytics is optional. */ } };
  function envelope(events, language) {
    return {visitor_id:context.visitor, session_id:tab.id, card_id:context.card,
      locale:language, route, consent:true, first:context.first, last:context.last, events};
  }
  function send() {
    clearTimeout(timer);
    if (!allowed() || !pending.length) return;
    const batch = pending.splice(0,20);
    const controller = new AbortController();
    const body = JSON.stringify(envelope(batch.map(x => x.event),batch[0].language));
    requests.add(controller);
    original.call(window, '/api/funnel/events', {method:'POST', body,
      headers:{'Content-Type':'application/json'}, referrerPolicy:'no-referrer',
      credentials:'same-origin', redirect:'error', keepalive:true, signal:controller.signal
    }).catch(() => {}).finally(() => requests.delete(controller));
    // A bounded copy of recent IDs also travels with a real submission. Retrying
    // analytics must never resend the submission or generate new conversion IDs.
  }
  function rememberTab() {
    tab.time = Date.now();
    if (persistent) write(sessionKey, tab, true);
  }
  function emit(name, details = {}, once = '') {
    if (!allowed() || (once && tab.seen.includes(once))) return;
    const language = lang();
    if (pending.length && pending[0].language !== language) send();
    const event = {id:uuid(),name,at:lastAt = Math.max(Date.now(), lastAt + 1),...details};
    if (once) tab.seen.push(once);
    rememberTab();
    pending.push({event,language});
    history.push({event,language});
    history = history.slice(-10);
    if (pending.length >= 10) send();
    else if (pending.length === 1) timer = setTimeout(() => safe(send), 180);
  }
  function productFor(button) {
    if (!button) return '';
    if (button.closest('.journey-online')) return 'card';
    const parent = button.closest('.journey-project-options');
    if (!parent) return '';
    const items = parent.querySelectorAll('button[aria-controls="journey-request"]');
    return button === items[0] ? 'site' : button === items[1] ? 'booking' : '';
  }
  function headers() {
    if (!allowed()) return {};
    const language = lang();
    const recent = history.filter(x => x.language === language).map(x => x.event);
    const body = envelope(recent, language);
    const product = route === 'newcard' ? 'site' :
      productFor(document.querySelector('#anketa button[aria-expanded="true"][aria-controls="journey-request"]'));
    if (product) body.product = product;
    return {'X-Scena-Funnel':JSON.stringify(body)};
  }
  function intakeFetch(input, init) {
    if (input !== '/api/intake/start' || init?.method !== 'POST' || !allowed())
      return original.apply(this, arguments);
    const options = safe(() => {
      const h = new Headers(init.headers);
      for (const [k,v] of Object.entries(headers())) h.set(k,v);
      return {...init, headers:h};
    });
    if (!options) return original.apply(this, arguments);
    const active = context;
    const response = original.call(this, input, options);
    response.then(r => {
      if (active !== context || !allowed() || ![400,413,429].includes(r.status)) return;
      r.clone().json().then(({code}) => {
        if (active === context && ['invalid_form','invalid_contact','invalid_photo','photo_too_large','rate_limited'].includes(code))
          emit('intake_failed',{code});
      }).catch(() => {});
    }).catch(() => {});
    return response;
  }

  // Observe only public layout and semantic controls. An outbound click cannot
  // prove a view on another host. No attempt to infer a payment from the UI.
  const waiting = new Map();
  function visible(el, fraction) {
    if (!el.isConnected || document.visibilityState !== 'visible' || el.closest('[hidden],details:not([open])')) return false;
    const b = el.getBoundingClientRect();
    if (!b.width || !b.height || getComputedStyle(el).visibility !== 'visible') return false;
    const w = Math.max(0, Math.min(innerWidth,b.right) - Math.max(0,b.left));
    const h = Math.max(0, Math.min(innerHeight,b.bottom) - Math.max(0,b.top));
    return w*h >= b.width*b.height*fraction;
  }
  function scan() {
    if (!allowed() || document.visibilityState !== 'visible') return;
    emit('landing_view',{},'landing.'+route);
    if (route !== 'home') return;
    if (!tab.seen.includes('example')) {
      for (const el of document.querySelectorAll('.showcase-object, #anketa .editor-example')) {
        const image = el.querySelector('img');
        if (image && image.complete && image.naturalWidth && visible(el, .25)) {
          emit('example_view',{example_id:'mb_studio'},'example');
          break;
        }
      }
    }
    if (document.querySelector('#anketa .journey-result')) {
      const card = document.querySelector('#anketa .journey-preview .personal-card');
      if (card && visible(card,.25)) emit('result_viewed',{},'result');
    }
    const live = new Set();
    for (const el of document.querySelectorAll('#anketa .journey-online, #anketa .journey-project-options button[aria-controls="journey-request"]')) {
      const product = productFor(el);
      if (!product || tab.seen.includes('offer.'+product) || !visible(el,.5)) continue;
      live.add(el);
      if (!waiting.has(el)) waiting.set(el, setTimeout(() => safe(() => {
        waiting.delete(el);
        if (allowed() && visible(el,.5)) emit('offer_viewed',{product},'offer.'+product);
      }),1000));
    }
    for (const [el,t] of waiting) if (!live.has(el)) { clearTimeout(t); waiting.delete(el); }
  }
  function clearViews() {
    for (const t of waiting.values()) clearTimeout(t);
    waiting.clear();
    cancelAnimationFrame(refreshFrame);
    refreshFrame = null;
  }
  function schedule() {
    if (!refreshFrame && allowed()) refreshFrame = requestAnimationFrame(() => {
      refreshFrame = null;
      safe(scan);
    });
  }
  function onEdit(e) {
    if (e.isTrusted && e.target.closest?.('#anketa .journey-editor form:not(.card-request)'))
      safe(() => emit('card_started',{},'started'));
  }
  function onClick(e) {
    if (!e.isTrusted || !allowed()) return;
    safe(() => {
      const el = e.target.closest?.('#anketa button[aria-controls="journey-request"]');
      if (el && el.getAttribute('aria-expanded') !== 'true') {
        const product = productFor(el);
        if (product) emit('offer_selected',{product});
      }
      if (e.target.closest?.('a.studio-card-link, a.example-title, a.scene-case-link, #anketa .journey-next a.journey-text-button'))
        emit('example_clicked',{example_id:'mb_studio'});
    });
  }
  function resetCard() {
    if (!allowed()) return;
    send();
    clearViews();
    history = [];
    context.card = uuid();
    if (persistent) write(touchKey,context);
    tab.seen = tab.seen.filter(s => s.startsWith('landing.'));
    rememberTab();
    schedule();
  }

  function detach() {
    clearTimeout(timer);
    clearTimeout(expiryTimer);
    clearViews();
    observer?.disconnect();
    for (const controller of requests) controller.abort();
    requests.clear();
    context = tab = null;
    pending = []; history = [];
    if (window.fetch === intakeFetch) window.fetch = original;
    document.removeEventListener('input',onEdit,true);
    document.removeEventListener('click',onClick,true);
    document.removeEventListener('scroll',schedule,true);
    document.removeEventListener('load',schedule,true);
    window.removeEventListener('resize',schedule);
  }
  function erase() {
    detach();
    write(touchKey,null);
    write(sessionKey,null,true);
    cookie(0);
  }
  function activate(newChoice = false) {
    if (choice?.yes !== true || !bounded(choice.until) || !crypto?.randomUUID) return;
    const now = Date.now(), touch = incoming();
    // Isolated QA sessions never overwrite a normal visitor's attribution.
    if (touch.campaign.startsWith('scena_qa_')) persistent = false;
    else if (newChoice) persistent = write(choiceKey,choice);
    const stored = persistent ? read(touchKey) : null;
    const isReturn = stored?.until === choice.until && isID(stored.visitor) && isID(stored.card) &&
      clean(stored.first) && clean(stored.last);
    const first = isReturn ? clean(stored.first) : touch;
    const last = isReturn && (touch.source === 'direct' || touch.source === 'unknown')
      ? clean(stored.last) : touch;
    context = {until:choice.until, visitor:isReturn ? stored.visitor : uuid(),
      card:isReturn ? stored.card : uuid(), first,last};
    const previous = persistent ? read(sessionKey,true) : null;
    const continuation = previous?.visitor === context.visitor && isID(previous.id) &&
      Number.isSafeInteger(previous.time) && previous.time <= now && now - previous.time < 1800000 &&
      JSON.stringify(last) === JSON.stringify(clean(stored?.last));
    tab = {visitor:context.visitor,id:continuation ? previous.id : uuid(),seen:[]};
    if (continuation && Array.isArray(previous.seen))
      tab.seen = previous.seen.filter(s => /^(landing\.(home|newcard)|example|started|created|result|offer\.(card|site|booking))$/.test(s));
    if (persistent) {
      write(touchKey,context);
      cookie(Math.floor((choice.until - now)/1000));
    }
    rememberTab();
    window.fetch = intakeFetch;
    document.addEventListener('input',onEdit,true);
    document.addEventListener('click',onClick,true);
    document.addEventListener('scroll',schedule,{capture:true,passive:true});
    document.addEventListener('load',schedule,true);
    window.addEventListener('resize',schedule,{passive:true});
    observer = new MutationObserver(schedule);
    const root = document.getElementById('root');
    if (root) observer.observe(root,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden','open']});
    schedule();
    // JavaScript timers have a signed 32-bit millisecond limit.
    function expire() {
      if (bounded(choice?.until)) expiryTimer = setTimeout(expire,Math.min(86400000,choice.until-Date.now()));
      else { erase(); write(choiceKey,null); choice = null; display(false); }
    }
    expire();
  }
  window.scenaFunnel = Object.freeze({
    created: () => safe(() => emit('card_created',{},'created')),
    exported: () => safe(() => emit('html_exported')),
    reset: () => safe(resetCard),
    headers: () => safe(headers) || {}
  });

  const panel = document.createElement('aside');
  panel.id = 'scena-metrics';
  const css = document.createElement('style');
  css.textContent = [
    '#scena-metrics{box-sizing:border-box;font:400 14px/1.45 Manrope,Arial,sans-serif;text-align:left;color:#fefafa;background:#271923;padding:10px 16px max(10px,env(safe-area-inset-bottom))}',
    '#scena-metrics[data-open]{position:fixed;z-index:250;inset:auto 12px max(12px,env(safe-area-inset-bottom)) max(12px,env(safe-area-inset-left));width:min(445px,calc(100% - 24px));padding:18px;max-height:70vh;overflow:auto;border:1px solid #8b6679;border-radius:18px;box-shadow:0 8px 36px #16071555}',
    '#scena-metrics strong{font-size:16px;color:inherit;font-weight:600;line-height:1.3}',
    '#scena-metrics p{font:inherit;color:inherit;margin:9px 0 15px;letter-spacing:0}',
    '#scena-metrics div{display:flex;flex-wrap:wrap;gap:10px}',
    '#scena-metrics button{font:600 14px/1.25 Manrope,Arial,sans-serif;flex:1 1 100px;min-height:44px;border:1px solid #e2c1d0;background:#fae3ed;color:#311020;border-radius:24px;cursor:pointer;padding:9px 13px}',
    '#scena-metrics button:focus-visible{outline:2px solid white;outline-offset:3px}',
    '#scena-metrics [data-scena-metrics=settings]{font-size:13px;font-weight:400;color:#f5d7e5;background:transparent;text-decoration:underline;text-underline-offset:3px;padding:4px;border:0}',
    '@media print{#scena-metrics{display:none}}'
  ].join('');
  document.head.append(css);
  document.body.append(panel);
  const button = (action,label,fn) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.dataset.scenaMetrics = action;
    b.textContent = label;
    b.addEventListener('click',fn);
    return b;
  };
  function display(open) {
    const language = lang(), w = words[language], active = allowed();
    panel.lang = language;
    panel.setAttribute('aria-label',w[0]);
    panel.toggleAttribute('data-open',open);
    if (!open) {
      panel.replaceChildren(button('settings',w[0],() => {
        display(true);
        panel.querySelector('button').focus({preventScroll:true});
      }));
      return;
    }
    const heading = document.createElement('strong');
    heading.textContent = active ? w[7] : w[1];
    const message = document.createElement('p');
    message.textContent = w[2];
    const controls = document.createElement('div');
    controls.append(button('deny',active?w[5]:w[4],() => {
      erase();
      choice = {yes:false,until:Date.now()+lifetime};
      write(choiceKey,choice);
      display(false);
    }),button('allow',active?w[6]:w[3],() => {
      if (!allowed()) {
        choice = {yes:true,until:Date.now()+lifetime};
        safe(() => activate(true));
      }
      display(false);
    }));
    panel.replaceChildren(heading,message,controls);
  }
  new MutationObserver(() => {
    if (panel.lang !== lang()) display(panel.hasAttribute('data-open'));
  }).observe(document.documentElement,{attributes:true,attributeFilter:['lang']});
  function checkConsent() {
    if (!persistent || !choice) return;
    const current = read(choiceKey);
    if (!bounded(current?.until) || current.yes !== true || current.until !== choice.until) {
      detach();
      write(sessionKey,null,true);
      choice = current;
      persistent = false;
      display(false);
    }
  }
  window.addEventListener('storage',e => {
    if (e.key === choiceKey || e.key === null) checkConsent();
  });
  document.addEventListener('visibilitychange',() => {
    if (document.visibilityState === 'visible') {
      checkConsent(); schedule();
    } else {
      clearViews(); safe(send);
    }
  });
  window.addEventListener('pagehide',() => { clearViews(); safe(send); });
  window.addEventListener('pageshow',() => { checkConsent(); schedule(); });
  if (!bounded(choice?.until) || typeof choice?.yes !== 'boolean') {
    if (choice) { erase(); write(choiceKey,null); }
    choice = null;
  }
  if (choice?.yes === true) { persistent = true; safe(activate); }
  display(!choice);
})();
