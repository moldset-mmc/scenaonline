// Run from the repository root with node --test tests/js/anketa_state.test.cjs.
// No browser storage, database, clock delays or network are required.
const test = require('node:test');
const assert = require('node:assert/strict');
const {webcrypto} = require('node:crypto');
const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');
const vm = require('node:vm');

function editor(blocked = false) {
  const store = new Map();
  let now = 100000;
  const memory = {
    getItem: key => store.get(key) ?? null,
    setItem: (key, item) => store.set(key, item),
    removeItem: key => store.delete(key)
  };
  const context = vm.createContext({
    crypto: webcrypto, TextEncoder, AbortController, Date: {now: () => now},
    setTimeout() {}, clearTimeout() {},
    localStorage: memory,
    sessionStorage: blocked ? new Proxy({}, {get() { throw Error('blocked'); }}) : memory,
    Zl: 'fixture-card', Tn: JSON.parse, Ox: draft => JSON.stringify({draft})
  });
  for (const file of ['anketa.js', 'anketa_state.js']) {
    vm.runInContext(readFileSync(resolve(__dirname, '../../scena_web', file), 'utf8'), context);
  }
  const send = (lang, goal = 'card', photo = []) =>
    context.sceneRequestIdentity(goal, {name:'Example', contact:'test@example.invalid',
      languages:[lang]}, photo, lang, 0);
  return {context, send, store, advance: ms => { now += ms; }};
}

test('A retry after switching language uses the original ID and payload language', async () => {
  const {context, send, store} = editor();
  const first = await send('ro');
  const second = await send('ru');
  assert.equal(first.id, second.id);
  assert.equal(second.answers.languages[0], 'Română');
  const cached = [...store.values()][0];
  assert.doesNotMatch(cached, /example|test@|consent|uploadToken/i);
  assert.deepEqual(Object.keys(JSON.parse(cached)[0]).sort(), ['expires','id','key','lang']);
  assert.notEqual((await send('ru', 'booking')).id, first.id);
  assert.notEqual((await send('ru', 'card', [{sha256:'changed'}])).id, first.id);
  context.forgetSceneRequest(first.id);
  assert.notEqual((await send('ro')).id, first.id);
});

test('Expiry, bounded storage and blocked storage', async () => {
  const {send, context, advance} = editor();
  const first = await send('ru');
  advance(30 * 60 * 1000);
  assert.notEqual((await send('ru')).id, first.id);
  for (let i=0; i<30; i++) await send('ro', 'card', [{sha256:String(i)}]);
  assert.equal(context.readSceneAttempts().length, 24);
  const denied = editor(true);
  assert.equal((await denied.send('ru')).id, (await denied.send('ro')).id);
  assert.equal(denied.store.size, 0);
});

test('A stale editor cannot overwrite or clear the draft saved by another tab', () => {
  const {context, store} = editor();
  const slot = context.openSceneDraft();
  const report = [];
  const fresh = JSON.stringify({draft:{name:'New'}});
  store.set('fixture-card', fresh);
  context.saveSceneDraft(slot, {draft:{name:'Old'},step:1,completed:[]}, v=>report.push(v));
  context.resetSceneDraft(slot, v=>report.push(v));
  assert.deepEqual(report, ['conflict','conflict']);
  assert.equal(store.get('fixture-card'), fresh);
  assert.equal(context.hasSceneContent({theme:'night'}), false);
});

test('Phone length and leading plus match server validation', () => {
  const {validIntakePhone} = editor().context;
  for (const phone of ['1234567', '+123 (456) 789-00', '123456789012345'])
    assert.equal(validIntakePhone(phone), true);
  for (const phone of ['123456', '1234567890123456', '++1234567', '12+34567', '1234567x'])
    assert.equal(validIntakePhone(phone), false);
});

// Cross-tab, offline and retry regressions from the 7135a7a audit.
test('Each non-empty field, one photo or one contact is enough for a draft', () => {
  const { context: c } = editor();
  for (const key of ['name', 'specialty', 'customSpecialty', 'city', 'tagline', 'contact']) {
    assert.equal(c.hasSceneContent({ [key]: 'A' }), true, key);
    assert.equal(c.hasSceneContent({ [key]: '   ' }), false);
  }
  assert.equal(c.hasSceneContent({ photo: 'p' }), true);
  assert.equal(c.hasSceneContent({ contacts: [{ value: 'x' }] }), true);
  assert.equal(c.hasSceneContent({ contacts: [{ value: ' ' }] }), false);
  assert.equal(c.hasSceneContent(null), false);
});
test('A fresh draft round-trips, marks valid steps, resets and clears once', () => {
  const { context: c, store } = editor();
  c.jl = (_, i) => (i === 1 ? { err: true } : {});
  c.Ox = (draft, step, completed) => JSON.stringify({ draft, step, completed });
  const events = [],
    notify = (v) => events.push(v);
  const slot = c.openSceneDraft();
  assert.equal(slot.initial, null);
  const a = { draft: { city: 'C' }, step: 1, completed: [0, 1, 2] };
  c.saveSceneDraft(slot, a, notify);
  c.saveSceneDraft(slot, a, notify);
  assert.deepEqual(events, [false]);
  assert.deepEqual(c.openSceneDraft().initial, { ...a, completed: [0, 2] });
  c.saveSceneDraft(slot, { ...a, step: 2 }, notify);
  assert.equal(c.openSceneDraft().initial.step, 2);
  c.saveSceneDraft(slot, { ...a, step: 2, completed: [] }, notify);
  assert.deepEqual(c.openSceneDraft().initial.completed, []);
  c.saveSceneDraft(slot, { ...a, draft: {} }, notify);
  assert.equal(store.size, 0);
  c.saveSceneDraft(slot, a, notify);
  c.resetSceneDraft(slot, notify);
  assert.equal(slot.last, null);
  assert.equal(slot.raw, null);
  assert.equal(store.size, 0);
  assert.deepEqual(events, Array(6).fill(false));
});
test('Distinct localized warnings and a storage listener are usable', () => {
  const { context: c, store } = editor();
  assert.match(c.draftConflict('ru'), /вкладке/);
  assert.match(c.draftConflict('ro'), /Schița/);
  let listener;
  c.window = {
    addEventListener: (t, f) => {
      assert.equal(t, 'storage');
      listener = f;
    },
    removeEventListener: (t, f) => {
      assert.equal(t, 'storage');
      assert.equal(f, listener);
      listener = null;
    }
  };
  const events = [];
  const stop = c.watchSceneDraft(c.openSceneDraft(), (v) => events.push(v));
  listener({ key: null });
  store.set('fixture-card', 'new');
  listener({ key: 'unrelated' });
  listener({ key: 'fixture-card' });
  listener({ key: null });
  assert.deepEqual(events, ['conflict', 'conflict']);
  stop();
  assert.equal(listener, null);
});
test('Retry identity lasts for exactly 30 minutes and survives a reload', async () => {
  const { send, store, advance, context: c } = editor();
  const first = await send('ru');
  assert.equal(first.answers.languages[0], 'Русский');
  const key = 'scena.intake.attempts.v1',
    saved = store.get(key),
    item = JSON.parse(saved)[0];
  assert.match(item.key, /^[a-f0-9]{64}$/);
  assert.equal(item.expires, 1900000);
  const restored = editor();
  restored.store.set(key, saved);
  assert.equal((await restored.send('ro')).id, first.id);
  advance(1799999);
  assert.equal((await send('ru')).id, first.id);
  advance(1);
  assert.equal(c.readSceneAttempts().length, 0);
  assert.equal(store.has(key), false);
  const next = await send('ro');
  assert.notEqual(next.id, first.id);
  const other = await send('ru', 'site');
  c.forgetSceneRequest(next.id);
  assert.equal(c.readSceneAttempts().length, 1);
  assert.equal(c.readSceneAttempts()[0].id, other.id);
  c.resetSceneDraft(c.openSceneDraft(), () => {});
  assert.equal(store.size, 0);
  await assert.rejects(send('ru'));
});
test('Reject malformed retry envelopes, remove expired records, keep good ones', async () => {
  const { send, store } = editor();
  await send('ru');
  const key = 'scena.intake.attempts.v1',
    item = JSON.parse(store.get(key))[0];
  for (const change of [
    { extra: true },
    { id: 'x' },
    { key: 'x' },
    { lang: 'de' },
    { expires: '101000' },
    { expires: 99999 },
    { expires: 100000 },
    { expires: 1900001 },
    { expires: 180001.5 }
  ]) {
    const x = editor();
    x.store.set(key, JSON.stringify([null, { ...item, ...change }, item]));
    assert.deepEqual(JSON.parse(JSON.stringify(x.context.readSceneAttempts())), [item]);
    assert.deepEqual(JSON.parse(x.store.get(key)), [item]);
  }
});
test('Storage failure is reported when saving or clearing', () => {
  const { context: c } = editor(),
    ev = [];
  const slot = c.openSceneDraft();
  c.localStorage = {};
  c.saveSceneDraft(slot, { draft: { name: 'A' }, step: 1, completed: [] }, (v) => ev.push(v));
  c.resetSceneDraft(slot, (v) => ev.push(v));
  assert.deepEqual(ev, [true, true]);
});
test('Set a real expiry interval, discard external timer, leave empty storage alone', async () => {
  const { context: c, send, store } = editor();
  let task = null,
    tick = null;
  c.setTimeout = (cb, ms) => {
    task = cb;
    tick = ms;
    return 'timer';
  };
  c.clearTimeout = (id) => {
    if (id === 'timer') task = null;
  };
  c.readSceneAttempts();
  assert.equal(task, null);
  const saved = await send('ro');
  assert.equal(typeof task, 'function');
  assert.equal(tick, 30 * 60 * 1000);
  assert.equal(JSON.parse([...store.values()][0])[0].id, saved.id);
  const writes = [];
  c.sessionStorage = {
    setItem: () => writes.push(1),
    removeItem: () => writes.push(0),
    getItem: () => null
  };
  assert.equal(c.readSceneAttempts()[0].id, saved.id);
  assert.equal(writes.length, 0);
  c.forgetSceneRequest(saved.id);
  assert.equal(task, null);
});
test('Reloaded cache trims to 24 and avoids rewriting exactly 24 on read', async () => {
  const { send, store } = editor();
  await send('ro');
  const key = 'scena.intake.attempts.v1',
    item = JSON.parse(store.get(key))[0];
  for (const n of [24, 25]) {
    const { context: c, store: s } = editor();
    s.set(
      key,
      JSON.stringify(Array.from({ length: n }, () => ({ ...item, id: webcrypto.randomUUID() })))
    );
    let writes = 0;
    c.sessionStorage = {
      getItem: (k) => s.get(k),
      setItem: (k, v) => {
        s.set(k, v);
        writes++;
      }
    };
    assert.equal(c.readSceneAttempts().length, 24);
    assert.equal(JSON.parse(s.get(key)).length, 24);
    assert.equal(writes, n === 25 ? 1 : 0);
  }
});
test('Filter irrelevant cross-tab events and ignore duplicate writes', () => {
  const { context: c, store } = editor(),
    ev = [],
    notify = (v) => ev.push(v);
  let listener,
    writes = 0;
  c.window = { addEventListener: (t, f) => (listener = f) };
  const slot = c.openSceneDraft(),
    a = { draft: { name: 'Ana' }, step: 0, completed: [] };
  c.watchSceneDraft(slot, notify);
  c.localStorage = {
    getItem: (k) => store.get(k) ?? null,
    setItem: (k, v) => {
      writes++;
      store.set(k, v);
    }
  };
  c.saveSceneDraft(slot, a, notify);
  c.saveSceneDraft(slot, { ...a, step: 1 }, notify);
  assert.equal(writes, 1);
  store.clear();
  listener({ key: 'noise' });
  assert.deepEqual(ev, [false, false]);
  listener({ key: null });
  assert.equal(ev.at(-1), 'conflict');
  listener({ key: 'fixture-card' });
  assert.equal(ev.length, 4);
  c.localStorage = {};
  listener({ key: 'fixture-card' });
  assert.equal(ev.at(-1), true);
});
test('Client uses abort signal, 45s timeout, clears timers, validates uploads', async () => {
  const { context: c } = editor();
  let timeout,
    clears = 0,
    task;
  c.setTimeout = (f, ms) => {
    task = f;
    timeout = ms;
    return 21;
  };
  c.clearTimeout = (id) => {
    assert.equal(id, 21);
    clears++;
  };
  async function reply(body, action = 'PUT') {
    c.fetch = async (url, options) => {
      assert.equal(url, '/photos/0');
      assert.equal(options.method, action);
      assert.equal(timeout, 45000);
      assert.equal(options.signal.aborted, false);
      task();
      assert.equal(options.signal.aborted, true);
      return { ok: true, status: 200, json: async () => body };
    };
    return c.intakeFetch('/photos/0', { method: action }, 'test');
  }
  assert.equal((await reply({ uploaded: true })).uploaded, true);
  for (const body of [{ uploaded: false }, { uploaded: 'true' }, null, {}])
    await assert.rejects(reply(body), (e) => e.code === 'service_error');
  assert.equal((await reply({ ready: true }, 'GET')).ready, true);
  await assert.rejects(reply(null, 'POST'));
  assert.equal(clears, 7);
});
test('Only a 409/410 on start drops the pending request identity', async () => {
  for (const url of ['/start', '/send', '/start/inner']) {
    for (const status of [400, 408, 409, 410, 411, 429, 500, 503]) {
      const { context: c, send } = editor();
      const a = await send('ru');
      c.fetch = async () => ({ ok: false, status, json: async () => ({ code: 'backend detail' }) });
      await assert.rejects(
        c.intakeFetch(url, { method: 'POST' }, a.id),
        (e) => e.code === 'service_error'
      );
      const b = await send('ru');
      assert.equal(a.id !== b.id, url === '/start' && [409, 410].includes(status), url + ' ' + status);
    }
  }
});
test('Restore a mixed list of attempts after a real tab reload', async () => {
  const a = editor(),
    b = editor();
  const saved = [];
  for (const lang of ['ru', 'ro']) {
    for (const city of ['Chișinău', 'Bălți', 'Кишинёв']) {
      const payload = { name: 'Ana', city, contact: 'test@example.invalid', languages: [lang] };
      const goal = lang === 'ro' ? 'card' : 'site';
      const result = await a.context.sceneRequestIdentity(goal, payload, [], lang, 0);
      saved.push({ lang, city, goal, payload, id: result.id });
    }
  }
  assert.equal(new Set(saved.map((i) => i.id)).size, 6);
  for (const [k, v] of a.store) b.store.set(k, v);
  for (const { lang, goal, payload, id } of saved) {
    const r = await b.context.sceneRequestIdentity(goal, payload, [], lang, 0);
    assert.equal(r.id, id);
  }
});
test('A pending 7135a7a request retains its ID when reopening after a release', async () => {
  const x = editor();
  const original = {
    key: 'fce16dc5f71e1071a308d35abba9d0eceabac1b9ab8012290e70ed8c52748fea',
    id: '2cd77e6a-f891-4bc6-83ad-e86d8da8016f',
    lang: 'ro',
    expires: 1900000
  };
  x.store.set('scena.intake.attempts.v1', JSON.stringify([original]));
  const answer = { name: 'Ana', city: 'Chișinău', contact: 'test@example.invalid', languages: ['ru'] };
  const result = await x.context.sceneRequestIdentity('card', answer, [], 'ru', 0);
  assert.equal(result.id, original.id);
  assert.equal(result.answers.languages[0], 'Română');
});
