const registryLabels = {
  ru: [
    "Черновик остаётся в этом браузере. Для выдачи файла понадобится подтверждённая почта.",
    "При выдаче даже бесплатной визитки SCENA сохранит вашу подтверждённую почту, имя и контакты с визитки в закрытом реестре. Фото останется на устройстве. Это не подписка на рассылку.",
    "Выпуск не подтверждён. Черновик остаётся в форме. Проверьте почту и повторите попытку."
  ],
  ro: [
    "Schița rămâne în acest browser. Pentru descărcare ai nevoie de o adresă de e-mail confirmată.",
    "Chiar și pentru o carte gratuită, SCENA păstrează adresa de e-mail confirmată, numele și contactele de pe carte într-un registru privat. Fotografia rămâne pe dispozitiv. Nu te înscriem la newsletter.",
    "Emiterea nu a fost confirmată. Schița a rămas în formular. Verifică e-mailul și încearcă din nou."
  ],
  en: [
    "Your draft stays in this browser. To download your card, confirm your email.",
    "Even for free cards, SCENA saves your verified email, the name and the contact details on the card in a private register. Your photo stays on your device. This does not subscribe you to marketing.",
    "We could not confirm this issue. Your draft is still here. Check your email and try again."
  ]
};
// Shared by the three editor locales. Grants live only in this page and work.
// No cookie credentials, URL tokens, or marketing events are used for issue.
const registryWords={
 ru:["Подтвердите почту","Адрес для подтверждения","Получить код","Код из письма","Подтвердить и продолжить","Назад","Отмена","Введите восемь цифр из письма. Код действует 10 минут.","Проверьте код или запросите новый.","Слишком много попыток. Подождите и попробуйте снова.","Сейчас не удаётся связаться с реестром. Повторите попытку.","Проверьте адрес электронной почты.","Обновите страницу и повторите выдачу. Если ошибка повторится, обратитесь в SCENA.","Сохраните черновик в одной вкладке. Если он открыт в другой, обновите страницу.","Чтобы скачать визитку, разрешите сохранение данных сайта в этом браузере.","После проверки мы сохраним адрес в закрытом реестре владельца SCENA, даже если вы не скачаете файл. На визитку попадут только контакты, которые вы указали в анкете."],
 ro:["Confirmă adresa de e-mail","Adresa de e-mail","Trimite codul","Codul din e-mail","Confirmă și continuă","Înapoi","Anulează","Introdu cele opt cifre din e-mail. Codul este valabil 10 minute.","Verifică codul sau solicită altul.","Prea multe încercări. Așteaptă puțin și încearcă din nou.","Registrul nu este disponibil. Încearcă din nou.","Verifică adresa de e-mail.","Reîncarcă pagina și încearcă din nou. Dacă problema persistă, contactează SCENA.","Păstrează o singură filă pentru această schiță. Dacă e deschisă în altă filă, reîncarcă pagina.","Pentru a descărca, permite browserului să salveze datele site-ului.","După verificare, adresa se păstrează în registrul privat al proprietarului SCENA, chiar dacă nu descarci fișierul. Pe carte vor apărea doar datele de contact din formular."],
 en:["Verify your email","Email for verification","Send code","Email code","Verify and continue","Back","Cancel","Enter the eight digits from your email. The code expires in 10 minutes.","Check your code or request a new one.","Too many attempts. Wait a little and try again.","The register is unavailable. Please try again.","Check your email address.","Reload this page and try again. If the problem persists, contact SCENA.","Use one tab for your draft. If it is open in another tab, reload this page.","Allow site storage in your browser to download this card.","Once verified, your email is saved in the SCENA owner’s private register even if you do not download the file. Only contact details you selected in the form will appear on your card."]
};
function registryMessage(locale,err) {
  const why=err?.message, text=registryWords[locale];
  if (why==="cancelled") return "";
  if (why==="review" || why==="conflict") return text[12];
  if (why==="changed") return text[13];
  if (err?.name==="QuotaExceededError" || err?.name==="SecurityError") return text[14];
  if (why==="slow") return text[9];
  return registryLabels[locale][2];
}
const registryClient=(()=>{
  const valid=x=>typeof x==="string"&&/^[A-Za-z0-9_-]{43}$/.test(x);
  let grant="", bound="";
  function forget(){grant="";bound="";}
  async function post(action,input,authenticated=true) {
    if (location.origin!=="https://scena.life") throw Error("origin");
    const headers={"Content-Type":"application/json"};
    if (authenticated) {
      if (!grant) throw Error("session");
      headers.Authorization="Bearer "+grant;
    }
    const controller=new AbortController(), timer=setTimeout(()=>controller.abort(),20000);
    try {
      const response=await fetch("https://create.scena.life/cabinet/anketa/"+action,{
        method:"POST", credentials:"omit", mode:"cors", cache:"no-store", redirect:"error",
        referrerPolicy:"no-referrer", headers, body:JSON.stringify(input), signal:controller.signal
      });
      if (authenticated && response.status===401) { forget(); throw Error("session"); }
      const body=await response.json();
      if (!response.ok || !body || typeof body!=="object" || Array.isArray(body)) {
        if (authenticated && body?.error==="conflict") forget();
        throw Error(["code","slow","invalid","conflict","review"].includes(body?.error)
          ? body.error:"unavailable");
      }
      return body;
    } finally { clearTimeout(timer); }
  }
  async function challenge(locale) {
    const t=registryWords[locale];
    return new Promise((resolve,reject)=>{
      const d=document.createElement("dialog");
      d.lang=locale;
      d.id="scena-verify";
      d.setAttribute("aria-labelledby","scena-verify-title");
      d.innerHTML=`<style>
#scena-verify{box-sizing:border-box;border:0;padding:clamp(18px,5vw,30px);width:min(428px,94vw);max-height:92dvh;overflow-y:auto;background:#fffaf7;color:#32212d;border-radius:20px;box-shadow:0 24px 96px #1d101f50;font:15px/1.48 Manrope,Arial,sans-serif;text-align:left;margin:auto}
#scena-verify::backdrop{background:#21181db0}
#scena-verify h2{color:inherit;font:600 25px/1.18 Manrope,Arial,sans-serif;margin:9px 0 12px}
#scena-verify small{font-size:12px;letter-spacing:.15em;color:#843755;font-weight:bold}
#scena-verify p{margin:10px 0 16px;color:#533e47;overflow-wrap:anywhere}
#scena-verify label{font-weight:700}
#scena-verify input,#scena-verify button{box-sizing:border-box;display:block;width:100%;font:inherit;font-size:16px;border:1px solid #bba7ab;border-radius:12px;padding:12px;line-height:1.45}
#scena-verify input{margin:6px 0 12px;color:#24151c;background:white;text-align:left}
#scena-verify button{background:#772e49;color:white;border:0;font-weight:600;cursor:pointer}
#scena-verify button[type=button]{background:none;color:#722c48;padding:11px 6px 4px;font-size:14px}
#scena-verify button:disabled{opacity:.6;cursor:wait}
#scena-verify footer{display:flex;gap:12px}
#scena-verify [role=alert]{color:#982130;margin:7px 0}
#scena-verify [hidden]{display:none}
#scena-verify :focus-visible{outline:2px solid #953858;outline-offset:2px}
</style>
<small>SCENA.LIFE</small><h2 id="scena-verify-title"></h2>
<p id="scena-verify-note"></p><form>
<label for="scena-verify-email"></label><input type="email" id="scena-verify-email" maxlength="254" autocomplete="email" required>
<label for="scena-verify-code"></label><input type="text" inputmode="numeric" pattern="[0-9]{8}" autocomplete="one-time-code" maxlength="8" id="scena-verify-code" required>
<div role="alert"></div><button id="scena-verify-submit" type="submit"></button>
<footer><button type="button"></button><button type="button"></button></footer></form>`;
      const el=selector=>d.querySelector(selector);
      const email=el("#scena-verify-email"), code=el("#scena-verify-code"), submit=el("#scena-verify-submit");
      const [back,cancel]=d.querySelectorAll("button[type=button]");
      const feedback=el("[role=alert]");
      let ticket="",busy=false,finished=false;
      el("h2").textContent=t[0];
      el("label[for=scena-verify-email]").textContent=t[1];
      el("label[for=scena-verify-code]").textContent=t[3];
      back.textContent=t[5];cancel.textContent=t[6];
      function mode(next) {
        ticket=next;
        email.hidden=email.disabled=email.labels[0].hidden=!!ticket;
        code.hidden=code.disabled=code.labels[0].hidden=back.hidden=!ticket;
        submit.textContent=t[ticket?4:2];
        el("p").textContent=ticket?(email.value.trim()+" · "+t[7]):t[15];
        feedback.textContent="";code.value="";
        (ticket?code:email).focus();
      }
      function done(value) {
        if (finished) return;
        finished=true;
        if (d.open) d.close();
        d.remove();
        if (value) resolve(value); else reject(Error("cancelled"));
      }
      back.onclick=()=>mode("");cancel.onclick=()=>done();
      d.oncancel=e=>{e.preventDefault();done()};
      el("form").onsubmit=async e=>{
        e.preventDefault();
        if (busy) return;
        busy=submit.disabled=back.disabled=true;
        email.readOnly=code.readOnly=true;
        feedback.textContent="";
        try {
          if (ticket) {
            const answer=await post("confirm",{ticket,code:code.value,locale},false);
            if (!valid(answer.grant)) throw Error("unavailable");
            done(answer.grant);
          } else {
            const sent=await post("start",{email:email.value.trim(),locale},false);
            if (!valid(sent.ticket)) throw Error("unavailable");
            if (!finished) mode(sent.ticket);
          }
        } catch(err) {
          const reason=err?.message;
          feedback.textContent=t[reason==="slow"?9:reason==="review"||reason==="conflict"?12:
            reason==="code"||reason==="invalid"?(ticket?8:11):10];
          code.value="";
          if (!finished) (ticket?code:email).focus();
        } finally {
          email.readOnly=code.readOnly=busy=submit.disabled=back.disabled=false;
        }
      };
      document.body.append(d);
      try { d.showModal();mode(""); } catch(err) {d.remove();reject(err)}
    });
  }
  return {
    async prepare(input,card) {
      if (bound!==card) forget();
      if (grant) {
        try { return await post("prepare",input); }
        catch(err) {if (err?.message!=="session") throw err;}
      }
      grant=await challenge(input.locale);
      bound=card;
      return post("prepare",input);
    },
    reserve:input=>post("reserve",input),
    commit:input=>post("commit",input),
    forget
  };
})();
const registryUuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
async function registryDigest(data) {
  const bytes=await crypto.subtle.digest("SHA-256",data);
  return Array.from(new Uint8Array(bytes),x=>x.toString(16).padStart(2,"0")).join("");
}
function registrySlot(slot, draft, step, completed) {
  const obj=JSON.parse(Ox(draft,step,completed));
  if (slot.work) obj.registryWork=slot.work;
  return JSON.stringify(obj);
}
function registryAttempt(key) {
  let id=sessionStorage.getItem(key);
  if (!registryUuid.test(id)) {
    id=crypto.randomUUID();
    sessionStorage.setItem(key,id);
  }
  return id;
}
async function registeredExport(element,draft,locale,format,slot) {
  if (slot.issuing) throw Error("busy");
  slot.issuing=true;
  const reset=sceneResetVersion;
  let key;
  const gate=registryClient;
  const unchanged=()=>{
    if (reset!==sceneResetVersion || !element.isConnected ||
        localStorage.getItem(Zl)!==slot.raw || slot.last.draft!==draft)
      throw Error("changed");
  };
  try {
    unchanged();
    if (!["html","pdf"].includes(format)) throw Error("format");
    const bind=()=>{
      unchanged();
      if (!slot.raw || !slot.work || JSON.parse(slot.raw).registryWork!==slot.work) {
        slot.work ||= crypto.randomUUID();
        const raw=registrySlot(slot,draft,slot.last.step,slot.last.completed);
        localStorage.setItem(Zl,raw);
        slot.raw=raw;
      }
      return slot.work;
    };
    const card=navigator.locks?.request ? await navigator.locks.request("scena.draft.id",bind) : bind();
    unchanged();
    const session=await gate.prepare({source:"anketa",locale},card);
    unchanged();
    if (session?.verified!==true) throw Error("unverified");
    // Normalize through the existing draft parser for a stable reload identity.
    const clean=Tn(Ox(draft,3,[0,1,2]));
    if (!clean || clean.step!==3) throw Error("invalid draft");
    const revision=await registryDigest(new TextEncoder().encode(JSON.stringify([locale,clean.draft])));
    const seen=new Set();
    const contacts=scenaValidContacts(draft).filter(c=>{
      const key=c.type+"|"+c.href;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    }).map(c=>({
      type:c.type==="Телефон"?"phone":c.type.toLowerCase(),value:c.value.trim()
    }));
    key="scena.issue.v1."+card+"."+revision+"."+format;
    const request_id=registryAttempt(key);
    const snapshot=element.cloneNode(true);
    const select=element.querySelector("[data-qr-select]");
    if (select) snapshot.querySelector("[data-qr-select]").value=select.value;
    unchanged();
    const res=await gate.reserve({source:"anketa",locale,format,request_id,card,revision,
      kind:"personal",plan:"free",title:draft.name.trim(),contacts});
    unchanged();
    const {number,version}=res;
    if (res.card!==card || typeof number!=="string" || !/^SC-\d{6,19}$/.test(number) ||
        /^SC-0+$/.test(number) || !Number.isSafeInteger(version) || version<1) throw Error("reserve");
    const stamp=number+" v"+version;
    const numbered={...draft,registryStamp:stamp};
    const blob=format==="pdf"?await scenaCardPdf(numbered,locale):await sceneLightHtml(snapshot,numbered,locale);
    if (!(blob instanceof Blob) || !blob.size) throw Error("empty");
    const sha256=await registryDigest(await blob.arrayBuffer());
    unchanged();
    const done=await gate.commit({request_id,card,number,version,format,sha256,size:blob.size});
    unchanged();
    if (done?.status!=="issued" || done.card!==card || done.number!==number ||
        done.version!==version || done.format!==format) throw Error("receipt");
    try { sessionStorage.removeItem(key); } catch {}
    return {blob,stamp};
  } catch (error) {
    // A conflicting receipt cannot be retried under that request ID. A
    // timeout, in contrast, must retry the same request and the same work.
    if (error?.message==="conflict" && key) {
      try { sessionStorage.removeItem(key); } catch {}
    }
    throw error;
  } finally { slot.issuing=false; }
}
