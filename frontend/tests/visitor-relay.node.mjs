import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import handler, { maskedNetwork } from '../api/visitor-activity.js';

test('masks both address families and rejects chains, ports and zones', () => {
  assert.equal(maskedNetwork('8.8.8.8'), '8.8.8.0/24');
  assert.equal(maskedNetwork('2001:4860:abcd:12::1234'), '2001:4860:abcd::/48');
  assert.equal(maskedNetwork('8.8.8.8, 1.1.1.1'), null);
  assert.equal(maskedNetwork('8.8.8.8:443'), null);
  assert.equal(maskedNetwork('fe80::1234%eth0'), null);
});

test('opt-in relay forwards only validated masked metadata + signed payload', async (t) => {
  t.mock.method(Date, 'now', () => 1798526400000);
  const saved = {...process.env};
  t.after(() => { process.env = saved; });
  const calls = [];
  const oldFetch = globalThis.fetch;
  globalThis.fetch = async (...args) => { calls.push(args); return new Response(null, {status: 204}); };
  t.after(() => { globalThis.fetch = oldFetch; });
  const secret = 'synthetic-test-secret-0000000000000000000';
  Object.assign(process.env, {
    VERCEL_ENV: 'production',
    VISITOR_ACTIVITY_COLLECT: '1',
    VISITOR_ACTIVITY_RELAY_SECRET: secret,
    VISITOR_ACTIVITY_BACKEND_ORIGIN: 'https://synthetic.example.invalid',
  });
  const base = {method: 'POST', headers: {
    origin: 'https://lexara-top.vercel.app', 'content-length': '32', 'content-type': 'application/json',
    'x-vercel-forwarded-for': '8.8.8.8', 'x-vercel-ip-country': 'US',
    'x-forwarded-for': '1.1.1.1',
  }, body: {path: '/', source: 'github.com'}};
  const res = {setHeader() {}, status() {return this;}, end() {}};
  await handler({...base, headers: {...base.headers, origin: 'https://evil.example.invalid'}}, res);
  await handler({...base, headers: {...base.headers, 'sec-gpc': '1'}}, res);
  await handler({...base, headers: {...base.headers, cookie: 'secret'}}, res);
  await handler({...base, headers: {...base.headers, authorization: 'secret'}}, res);
  await handler({...base, body: {...base.body, country: 'ZZ'}}, res);
  await handler({...base, body: {path: '/account', source: 'github.com'}}, res);
  await handler({...base, headers: {...base.headers, 'content-length': '999'}}, res);
  assert.equal(calls.length, 0);
  await handler(base, res);
  assert.equal(calls.length, 1);
  const [url, init] = calls[0];
  assert.equal(url, 'https://synthetic.example.invalid/visitor-activity/ingest');
  const body = JSON.parse(init.body);
  assert.deepEqual(Object.keys(body), ['event_id','path','source','country','network']);
  assert.equal(body.network, '8.8.8.0/24');
  assert.equal(body.country, 'US');
  assert.equal(init.headers['X-Visitor-Signature'],
    createHmac('sha256',secret).update(init.headers['X-Visitor-Time'] + '.' + init.body).digest('hex'));
  assert(!init.body.includes('8.8.8.8'));
  assert(!init.body.includes('1.1.1.1'));
  assert(!JSON.stringify(init.headers).includes('cookie'));
  await handler({...base, headers: {...base.headers, 'x-vercel-forwarded-for': '', 'x-vercel-ip-country': 'bogus'}}, res);
  assert.equal(JSON.parse(calls[1][1].body).network, null);
  assert.equal(JSON.parse(calls[1][1].body).country, null);
  await handler({...base, headers: {...base.headers, 'x-vercel-ip-country': 'XX'}}, res);
  assert.equal(JSON.parse(calls.at(-1)[1].body).country, null);
  await handler({...base, headers: {...base.headers, 'x-vercel-ip-country': 'ZZ'}}, res);
  assert.equal(JSON.parse(calls.at(-1)[1].body).country, null);
  let release;
  const hold = new Promise(resolve => { release = resolve; });
  const original = globalThis.fetch;
  globalThis.fetch = async (...args) => { calls.push(args); await hold; return new Response(null,{status:204}); };
  const first=handler(base,res), second=handler(base,res);
  await handler(base,res);
  assert.equal(calls.length,6); // pending bound prevents a third relay
  release();
  await Promise.all([first,second]);
  globalThis.fetch=original;
  for (let i = 0; i < 30; i++) await handler(base, res);
  assert.equal(calls.length, 20); // in-process relay limit, not a provider invocation cap
  process.env.VISITOR_ACTIVITY_COLLECT = '0';
  await handler(base, res);
  assert.equal(calls.length, 20);
});

test('a mismatched secret or cold-start timeout is not retried or exposed publicly', async (t) => {
  t.mock.method(Date, 'now', () => 1798526460000);
  const saved = {...process.env};
  t.after(() => { process.env = saved; });
  Object.assign(process.env, {
    VERCEL_ENV: 'production',
    VISITOR_ACTIVITY_COLLECT: '1',
    VISITOR_ACTIVITY_RELAY_SECRET: 'synthetic-wrong-relay-secret-00000000000',
    VISITOR_ACTIVITY_BACKEND_ORIGIN: 'https://synthetic.example.invalid',
  });
  const req = {method: 'POST', headers: {
    origin: 'https://lexara-top.vercel.app', 'content-length': '32', 'content-type': 'application/json',
  }, body: {path: '/', source: 'github.com'}};
  const calls = [];
  t.mock.method(globalThis, 'fetch', async (...args) => {
    calls.push(args);
    assert(args[1].signal instanceof AbortSignal);
    assert.equal(args[1].keepalive, undefined);
    if (calls.length === 1) return new Response(null, {status:403});
    throw new DOMException('Synthetic cold-start timeout', 'TimeoutError');
  });
  const status = [];
  const res = {setHeader() {}, status(value) {status.push(value); return this;}, end() {}};
  await handler(req,res);
  assert.equal(calls.length,1);
  await handler(req,res);
  assert.equal(calls.length,2);
  assert.deepEqual(status,[204,204]);
});
