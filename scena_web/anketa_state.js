// Keep the existing draft schema. A tab only writes if its snapshot changed
// and the last persisted version is still the one this tab read or wrote.
function hasSceneContent(draft) {
  return !!draft && (Boolean(draft.photo) ||
    ["name", "specialty", "customSpecialty", "city", "tagline", "contact"]
      .some(key => draft[key]?.trim()) ||
    Boolean(draft.contacts?.some(item => item.value?.trim())));
}

function openSceneDraft() {
  let raw;
  try { raw = localStorage.getItem(Zl); } catch { /* Storage may be blocked. */ }
  const value = Tn(raw);
  return {raw, initial:hasSceneContent(value?.draft) ? value : null, last:null};
}

function saveSceneDraft(slot, snapshot, report) {
  const {draft, step, completed} = snapshot;
  const previous = slot.last;
  if (previous?.draft === draft && previous.step === step && previous.completed === completed) return;
  try {
    const current = localStorage.getItem(Zl);
    if (current !== slot.raw) {
      report("conflict");
      return;
    }
    const next = hasSceneContent(draft)
      ? Ox(draft, step, completed.filter(index => !Object.keys(jl(draft, index)).length))
      : null;
    if (current !== next) {
      if (next === null) localStorage.removeItem(Zl);
      else localStorage.setItem(Zl, next);
    }
    slot.raw = next;
    slot.last = snapshot;
    report(false);
  } catch { report(true); }
}

function draftConflict(locale) {
  return locale === "ru"
    ? "В другой вкладке черновик изменён. Правки здесь не сохраняются. Скачайте визитку перед закрытием."
    : "Schița s-a schimbat în altă filă. Modificările de aici nu se salvează. Descarcă această carte de vizită înainte de a închide fila.";
}

function watchSceneDraft(slot, report) {
  readSceneAttempts();
  function changed(event) {
    if (event.key !== null && event.key !== Zl) return;
    try {
      if (localStorage.getItem(Zl) !== slot.raw) report("conflict");
    } catch { report(true); }
  }
  window.addEventListener("storage", changed);
  return () => window.removeEventListener("storage", changed);
}

// Only the submission identity is cached for this tab. Never persist contact
// details, photos, consent, provider tokens or raw answers in the retry cache.
const sceneRetryKey = "scena.intake.attempts.v1";
const sceneRetryLifetime = 30 * 60 * 1000;
let sceneRetryCache;
let sceneRetryTimer;
let sceneResetVersion = 0;

function saveSceneAttempts(items, persist = true) {
  sceneRetryCache = items.slice(-24);
  clearTimeout(sceneRetryTimer);
  if (persist) {
    try {
      if (sceneRetryCache.length) sessionStorage.setItem(sceneRetryKey, JSON.stringify(sceneRetryCache));
      else sessionStorage.removeItem(sceneRetryKey);
    } catch { /* The in-memory cache still covers navigation within the editor. */ }
  }
  if (sceneRetryCache.length) {
    const expires = Math.min(...sceneRetryCache.map(item => item.expires));
    sceneRetryTimer = setTimeout(readSceneAttempts, Math.max(1, expires - Date.now()));
  }
}

function readSceneAttempts() {
  const now = Date.now();
  let items = sceneRetryCache;
  if (!items) {
    try { items = JSON.parse(sessionStorage.getItem(sceneRetryKey)); } catch { /* Empty cache. */ }
  }
  const live = Array.isArray(items) ? items.filter(item =>
    item && Object.keys(item).length === 4 &&
    typeof item.key === "string" && /^[0-9a-f]{64}$/.test(item.key) &&
    typeof item.id === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(item.id) &&
    (item.lang === "ru" || item.lang === "ro" || item.lang === "en") &&
    Number.isSafeInteger(item.expires) && item.expires > now && item.expires <= now + sceneRetryLifetime
  ) : [];
  saveSceneAttempts(live, items != null && (items.length !== live.length || live.length > 24));
  return sceneRetryCache;
}

async function sceneRequestIdentity(goal, answers, manifest, locale, version) {
  // The visible language may change after a lost receipt. The server compares
  // the complete payload, so retry using the initial language as well as its ID.
  const normalized = JSON.stringify([goal, {...answers, languages:undefined}, manifest]);
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(normalized));
  if (version !== sceneResetVersion) throw new IntakeFailure("service_error");
  const key = Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, "0")).join("");
  const attempts = readSceneAttempts();
  let identity = attempts.find(item => item.key === key);
  if (!identity) {
    identity = {key, id:crypto.randomUUID(), lang:locale, expires:Date.now() + sceneRetryLifetime};
    saveSceneAttempts([...attempts, identity]);
  }
  return {id:identity.id, answers:{...answers, languages:[identity.lang === "ru" ? "Русский" : identity.lang === "en" ? "English" : "Română"]}};
}

function forgetSceneRequest(id) {
  saveSceneAttempts(readSceneAttempts().filter(item => item.id !== id));
}

function resetSceneDraft(slot, report) {
  sceneResetVersion++;
  saveSceneAttempts([]);
  slot.last = null;
  try {
    if (localStorage.getItem(Zl) !== slot.raw) {
      report("conflict");
      return;
    }
    localStorage.removeItem(Zl);
    slot.raw = null;
    report(false);
  } catch { report(true); }
}
