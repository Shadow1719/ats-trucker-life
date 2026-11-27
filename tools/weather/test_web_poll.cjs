const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

test('actions do not multiply the state polling loop', async () => {
  const timers = new Map(); let serial = 0, reads = 0;
  const context = vm.createContext({console, URLSearchParams, location: {search: ''},
    window: {addEventListener() {}}, document: {getElementById() {return null;}, body: {classList: {add() {}, remove() {}}}},
    setTimeout: (fn, ms) => {timers.set(++serial, {fn, ms}); return serial;},
    clearTimeout: id => timers.delete(id),
    fetch: async (url) => {if (url.startsWith('/api/state')) reads++;
      return {ok: true, json: async () => ({})};}});
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../../companion/web/common/core.js'), 'utf8'), context);
  await vm.runInContext('TL.poll()', context);
  for (let i = 0; i < 20; i++) await vm.runInContext('TL.send({a:"map_window"})', context);
  assert.equal(timers.size, 1);
  const timer = [...timers.values()][0]; timers.clear(); await timer.fn();
  assert.equal(reads, 2);
  assert.equal(timers.size, 1);
});
