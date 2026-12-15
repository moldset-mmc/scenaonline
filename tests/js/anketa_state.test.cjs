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
