import { afterEach, test } from 'node:test';
import assert from 'node:assert/strict';
import { api } from '../lib/api.js';

const originalFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = originalFetch; });

test('API requests keep the bearer token behind the local proxy', async () => {
  let received;
  globalThis.fetch = async (url, options) => {
    received = { url, options };
    return { ok: true, json: async () => ({ id: 7 }) };
  };
  assert.deepEqual(await api('/matches', { token: 'test-token', method: 'POST', body: { sport: 'squash' } }), { id: 7 });
  assert.equal(received.url, '/api/matches');
  assert.equal(received.options.headers.Authorization, 'Bearer test-token');
  assert.equal(received.options.body, '{"sport":"squash"}');
});

test('API errors expose the backend detail to the UI', async () => {
  globalThis.fetch = async () => ({ ok: false, status: 409, json: async () => ({ detail: 'Match is already confirmed' }) });
  await assert.rejects(api('/matches/1/confirm'), /Match is already confirmed/);
});
