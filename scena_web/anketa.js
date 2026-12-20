// This script runs in the private scope of the existing, hash-checked React app.
// The home page keeps its server navigation. The editor switches in place to
// preserve the pending photo, current step, contact and consent even without storage.
function changeSceneLocale(next, current, setLocale) {
  if (next === current || !["ro", "ru"].includes(next)) return;
  // Locale is selected by the route. Never replay a stale lang or an action
  // parameter when switching languages. Preserve campaign tags including repeats.
  const tags = new URLSearchParams();
  for (const [key, value] of new URLSearchParams(location.search)) {
    if (/^(?:utm_[a-z0-9_]+|gclid|fbclid|msclkid|ttclid)$/i.test(key)) tags.append(key, value);
  }
  const query = tags.toString();
  const path = (next === "ru" ? "/ru/" : "/") + (query ? "?" + query : "");
  if (location.hash !== "#anketa") return location.assign(path);
  if (location.protocol === "https:" || location.protocol === "http:") {
    history.replaceState(history.state, "", path + "#anketa");
  }
  setLocale(next);
}

function useEditorLocale(locale, setLocale) {
  fl.useEffect(() => {
    function sync() {
      if (location.pathname === "/" || location.pathname === "/ru/") {
        setLocale(location.pathname === "/" ? "ro" : "ru");
      }
    }
    window.addEventListener("popstate", sync);
    return () => window.removeEventListener("popstate", sync);
  }, [setLocale]);
  fl.useEffect(() => {
    if (document.documentElement.lang === locale) return;
    const canonical = document.querySelector('link[hreflang="' + locale + '"]').href;
    document.querySelector('link[rel="canonical"]').href = canonical;
    const title = ot(locale, "SCENA.LIFE — у каждого своя сцена");
    const description = ot(locale, "page.description");
    for (const [key, value] of Object.entries({
      "og:url": canonical, "og:title": title, "og:description": description,
      "og:locale": locale + "_MD", "twitter:title": title, "twitter:description": description
    })) {
      document.querySelector('meta[property="' + key + '"],meta[name="' + key + '"]')
        ?.setAttribute("content", value);
    }
  }, [locale]);
}

function validIntakePhone(value) {
  const digits = value.replace(/\D/g, "").length;
  return value.length <= 30 && /^\+?[0-9 ()-]+$/.test(value) && digits >= 7 && digits <= 15;
}

const intakeMessages = {
  invalid_contact: ["Verifică numărul de telefon, adresa de e-mail sau numele de utilizator Telegram.", "Проверьте телефон, адрес почты или имя в Telegram."],
  invalid_form: ["Verifică datele din cerere și acordul de trimitere.", "Проверьте данные заявки и согласие на отправку."],
  invalid_photo: ["Alege din nou fotografia în format JPG, PNG sau WebP.", "Выберите фото в формате JPG, PNG или WebP заново."],
  photo_too_large: ["Alege o fotografie de cel mult 4 MB.", "Выберите фото до 4 МБ."],
  expired: ["Cererea a expirat. Începe o cerere nouă.", "Срок заявки истёк. Начните новую заявку."],
  conflict: ["Datele s-au schimbat. Verifică cererea înainte de a încerca din nou.", "Данные изменились. Проверьте заявку перед повторной отправкой."],
  unavailable: ["Momentan nu primim cereri. Poți descărca în continuare cartea de vizită.", "Приём заявок временно недоступен. Визитку можно скачать."],
  rate_limited: ["Limita de cereri a fost atinsă. Încearcă mai târziu.", "Достигнут лимит заявок. Попробуйте позже."],
  forbidden: ["Deschide cererea pe SCENA.LIFE.", "Откройте заявку на SCENA.LIFE."],
  not_found: ["Cererea nu mai este disponibilă. Deschide o cerere nouă.", "Заявка больше недоступна. Откройте новую."],
  service_error: ["Nu am putut confirma trimiterea. Datele tale sunt încă în formular.", "Отправку подтвердить не удалось. Данные остались в форме."]
};

function intakeMessage(key, locale, translate) {
  return Object.prototype.hasOwnProperty.call(intakeMessages, key)
    ? intakeMessages[key][Number(locale === "ru")] : translate(key);
}

class IntakeFailure extends Error {
  constructor(code) {
    super("intake");
    this.code = typeof code === "string" && Object.prototype.hasOwnProperty.call(intakeMessages, code)
      ? code : "service_error";
  }
}

// The existing caller owns its request ID. A timeout must reuse the same ID.
// Never show provider text or treat an unexpected HTTP body as a receipt.
async function intakeFetch(url, options, id) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 45000);
  try {
    const response = await fetch(url, {...options, signal: controller.signal});
    const body = await response.json();
    if (!response.ok) {
      if (url.endsWith("/start") && (response.status === 409 || response.status === 410)) {
        forgetSceneRequest(id);
      }
      throw new IntakeFailure(body?.code);
    }
    if (!body || (options.method === "PUT" && body.uploaded !== true)) {
      throw new IntakeFailure("service_error");
    }
    return body;
  } finally {
    clearTimeout(timer);
  }
}

function useIntakeCheck(preview, setReady) {
  const [attempt, retry] = ga.useState(0);
  ga.useEffect(() => {
    if (preview) { setReady(false); return; }
    const controller = new AbortController();
    let active = true;
    const timer = setTimeout(() => controller.abort(), 18000);
    (async () => {
      let ready = false;
      try {
        const response = await fetch("/api/intake/status", {signal: controller.signal, cache: "no-store"});
        ready = response.ok && (await response.json()).ready === true;
      } catch { /* Offer an explicit retry, never an automatic submission. */ }
      finally { clearTimeout(timer); }
      if (active) setReady(ready);
    })();
    return () => { active = false; clearTimeout(timer); controller.abort(); };
  }, [preview, attempt, setReady]);
  return () => { setReady(null); retry(count => count + 1); };
}

function IntakeNotice({locale, preview, busy, retry}) {
  const h = ga.createElement;
  const text = (ro, ru) => locale === "ru" ? ru : ro;
  const status = preview
    ? text("În această previzualizare nu se trimit cereri. Poți descărca fișierele HTML și PDF.",
           "В превью отправка отключена. Визитку можно скачать в HTML и PDF.")
    : busy ? text("Verificăm dacă putem primi cererea…", "Проверяем доступность отправки…")
           : intakeMessage("unavailable", locale);
  return h("div", {className: "intake-notice"},
    h("p", {role: "status",tabIndex:-1}, status),
    !preview && h("button", {type: "button", className: "journey-secondary", onClick: retry, disabled: busy},
      text("Verifică din nou", "Проверить ещё раз")));
}

// The downloaded card is a standalone document with its own typography.
function restoreExportHeading(card) {
  const title = card.querySelector(".personal-card-copy h2");
  if (!title) return;
  const original = document.createElement("h3");
  original.textContent = title.textContent;
  title.replaceWith(original);
}

// The cap applies to all UTF-8 bytes of the finished download. Never mutate
// the user's draft, the on-screen preview, or the separate PDF's source.
const SCENE_HTML_LIMIT = 300000;
class SceneExportLimit extends Error {}

function sceneLimitMessage(locale) {
  return locale === "ru"
    ? "Визитка превышает 300 КБ. Уменьшите фото или сократите список контактов и попробуйте снова."
    : "Cartea de vizită depășește 300 kB. Micșorează fotografia sau scurtează lista de contacte și încearcă din nou.";
}

async function sceneLightHtml(element, draft, locale) {
  const html = await Wx(element, draft, locale);
  if (/data:application\/pdf[;,]|<a\s+data-share-pdf\b/i.test(html)) throw Error("unexpected PDF");
  const file = text => new Blob([text], { type: "text/html;charset=utf-8" });
  const original = file(html);
  if (original.size <= SCENE_HTML_LIMIT) return original;

  // Only re-encode if the photo actually takes the card over its limit.
  const src = draft.photo;
  if (!src || !/^data:image\/(jpeg|webp|png);base64,[A-Za-z0-9+/]+=*$/.test(src) ||
      !html.includes('src="' + src + '"') || original.size - src.length >= SCENE_HTML_LIMIT)
    throw new SceneExportLimit();
  const image = new Image();
  image.src = src;
  await image.decode();
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new SceneExportLimit();
  const edge = Math.max(image.naturalWidth, image.naturalHeight);
  for (let width = Math.min(edge, 1280); width >= 1; width = Math.floor(width * 0.75)) {
    const ratio = width / edge;
    canvas.width = Math.max(1, Math.round(image.naturalWidth * ratio));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * ratio));
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    for (const quality of [0.88, 0.74, 0.58]) {
      // WebKit may return PNG for an unsupported WebP encoder. Keep alpha
      // for PNG/WebP on that path; JPEG sources are already opaque.
      const type = src.startsWith("data:image/jpeg;") ? "image/jpeg" : "image/webp";
      const encoded = canvas.toDataURL(type, quality);
      if (!encoded.startsWith("data:image/")) throw new SceneExportLimit();
      const result = file(html.replace('src="' + src + '"', 'src="' + encoded + '"'));
      if (result.size <= SCENE_HTML_LIMIT) return result;
      if (encoded.startsWith("data:image/png;")) break;
    }
    if (width <= 320) break;
  }
  throw new SceneExportLimit();
}

// The same copy is used on direct entry, step navigation and language changes.
function editorCopy(locale, step, hasPhoto) {
  const ru = locale === "ru";
  return (ru ? [
    {title:"Как вас представить?", hint:"Так вас увидят на визитке.", action:"Перейти к фото"},
    {title:"Ваш портрет", hint:"Без фото покажем первую букву имени.", action:hasPhoto?"Выбрать стиль":"Продолжить без фото"},
    {title:"Стиль и контакты", hint:"Выберите фон и добавьте контакты.", action:"Посмотреть визитку"},
    {title:"Визитка готова", hint:"Сохраните визитку на устройстве.",
      download:"В HTML сохраняются анимация и QR-коды. PDF можно скачать отдельно."}
  ] : [
    {title:"Cum te prezentăm?", hint:"Așa va apărea numele tău pe cartea de vizită.", action:"Alege fotografia"},
    {title:"Portretul tău", hint:"Fără fotografie, afișăm inițiala numelui.", action:hasPhoto?"Alege stilul":"Continuă fără fotografie"},
    {title:"Stil și contacte", hint:"Alege fundalul și adaugă datele de contact.", action:"Vezi cartea de vizită"},
    {title:"Cartea ta de vizită e gata", hint:"Salvează cartea de vizită pe dispozitiv.",
      download:"Fișierul HTML păstrează animația și codurile QR. Poți descărca PDF-ul separat."}
  ])[step];
}

function editorNameLabel(locale) {
  return locale === "ru" ? "Имя или псевдоним" : "Nume sau pseudonim";
}

function editorSteps(locale, current, complete, select, disabled) {
  const h=Ce.createElement, ru=locale==="ru";
  const names=ru ? ["Имя","Фото","Стиль","Готово"] : ["Nume","Foto","Stil","Gata"];
  return names.map((name,index) => {
    const active=index===current, done=complete(index) && !active;
    const status=done ? (ru?", заполнено":", completat") : "";
    return h("button",{key:index,type:"button",disabled,onClick:()=>select(index),
        className:active?"is-current":done?"is-done":"",
        "aria-current":active?"step":undefined,
        "aria-label":(ru?"Шаг ":"Pasul ")+(index+1)+" "+name+status},
      done && h("span",{"aria-hidden":"true"},h(Za,{size:15})), h("strong",null,name));
  });
}

function studioCardUrl(locale) {
  return locale==="ru"?"https://mbstudio.scena.life/card/?lang=ru":"https://mbstudio.scena.life/card/?lang=ro";
}
function studioCardLabel(locale) {
  return locale==="ru"?"Открыть визитку MB Studio":"Vezi cartea de vizită MB Studio";
}
function EditorPreview({draft,step,locale,cardRef}) {
  const h=Ce.createElement, ru=locale==="ru";
  // The sample image is a visual guide only. Never put it into the draft,
  // request payload, actual card component, storage or export.
  const [openStep,open]=Ce.useState(null);
  const expanded=openStep===step;
  const [sampleDismissed,dismissSample]=Ce.useState(false);
  Ce.useEffect(()=>{open(null);},[step]);
  const sample=step===0 && !draft.name.trim() && !draft.photo && !sampleDismissed;
  const full=step===3||expanded;
  return h(Ce.Fragment,null,
    sample ? h("div",{className:"editor-example"},
      h("img",{src:scenePhoto,width:800,height:1000,alt:"",decoding:"async"}),
      h("div",{className:"example-copy"},
        h("span",null,ru?"Пример визитки":"Exemplu"),
        h("a",{className:"example-title",href:studioCardUrl(locale),target:"_blank",
          rel:"noopener noreferrer","aria-label":studioCardLabel(locale)},"MB Studio",
          h("svg",{"aria-hidden":true,viewBox:"0 0 16 16",fill:"none",stroke:"currentColor",
            strokeWidth:1.5,strokeLinecap:"round",strokeLinejoin:"round"},
            h("path",{d:"M3 13 13 3M4 3h9v9"})))),
      h("button",{type:"button",className:"example-close",onClick:()=>{
        dismissSample(true); open(null); document.getElementById("name")?.focus();
      },"aria-label":ru?"Скрыть пример":"Ascunde exemplul"},h(Tr,{size:18})))
    : h(_r,{draft,compact:!full,interactive:step===3,cardRef}),
    step!==3 && h("button",{type:"button",className:"preview-size","aria-expanded":expanded,
      onClick:event=>{
        const button=event.currentTarget;
        open(expanded?null:step);
        requestAnimationFrame(()=>{
          if(button.isConnected) button.scrollIntoView({block:"nearest",behavior:"instant"});
        });
      }},
      h("svg",{width:16,height:16,viewBox:"0 0 20 20",fill:"none",stroke:"currentColor",strokeWidth:1.6,
        strokeLinecap:"round",strokeLinejoin:"round","aria-hidden":"true"},
        h("path",{d:expanded?"M2 7h5V2M18 13h-5v5M7 7 2 2M13 13l5 5":"M3 8V3h5M17 12v5h-5M3 3l5 5M17 17l-5-5"})),
      expanded?(ru?"Свернуть":"Restrânge"):(ru?"Увеличить":"Mărește")));
}

function themeSample(draft,theme) {
  const initial=Array.from(draft.name.trim())[0]||"S";
  if(!draft.photo) return initial;
  return Ce.createElement("span",{className:"style-proof","data-design":theme.id},
    Ce.createElement("img",{src:draft.photo,alt:"",width:44,height:60,
      style:{objectPosition:"50% "+draft.photoY+"%"}}),initial);
}

function focusInView(element) {
  if(!element) return;
  element.focus({preventScroll:true});
  element.scrollIntoView({block:"nearest",behavior:"instant"});
}

function keepStepVisible(element,field,step) {
  if (!element) return;
  const box=element.getBoundingClientRect();
  const header=document.querySelector("#anketa .journey-header");
  const fits=box.bottom-(header?.getBoundingClientRect().top??0)<innerHeight-72;
  if(field) element.scrollIntoView({block:"center",behavior:"instant"});
  else if (fits && header) header.scrollIntoView({block:"start",behavior:"instant"});
  else element.scrollIntoView({block:"start",behavior:"instant"});
}

function requestErrorProps(message,ref,key) {
  const invalid=!!message && ref.current===key;
  return {"aria-invalid":invalid,"aria-describedby":invalid?"request-error":undefined};
}

function toggleRequest(button,current,goal,setGoal) {
  // Safari does not always focus a tapped button. Keep a stable return point.
  button.focus({preventScroll:true});
  setGoal(current===goal ? null : goal);
  if(current===goal) requestAnimationFrame(()=>{
    if(document.activeElement===button) button.scrollIntoView({block:"nearest",behavior:"instant"});
  });
}

function cardRequestLabel(locale,open) {
  if (locale==="ru") return open ? "Скрыть форму заявки" : "Открыть форму заявки";
  return open ? "Ascunde formularul" : "Deschide formularul";
}

function useRequestFocus(ready,contact,message,receipt) {
  const field=ga.useRef("");
  const wasUnavailable=ga.useRef(false);
  ga.useLayoutEffect(()=>{
    const panel=document.getElementById("journey-request");
    if (!panel) return;
    if(ready===false) wasUnavailable.current=true;
    // A late status response must not steal focus after a user moved elsewhere.
    const active=document.activeElement;
    if(active && active!==document.body && !panel.contains(active) &&
        !active.matches('[aria-controls="journey-request"]')) return;
    if(ready && wasUnavailable.current && contact.current) {
      wasUnavailable.current=false;
      focusInView(contact.current);
      return;
    }
    // Announce what opened without summoning the mobile keyboard on first use.
    const heading=panel.querySelector("h4,[role=status]");
    if (!heading) return;
    heading.focus({preventScroll:true});
    heading.scrollIntoView({block:"start",behavior:"instant"});
  },[ready,contact]);
  ga.useEffect(()=>{
    if(receipt) {
      const node=document.querySelector("#anketa .request-receipt");
      if(node) {node.tabIndex=-1;focusInView(node);}
    } else if(message && !field.current) {
      document.getElementById("request-error")?.scrollIntoView({block:"nearest"});
    }
  },[message,receipt]);
  return field;
}
