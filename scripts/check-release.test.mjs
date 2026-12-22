import assert from 'node:assert/strict';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { releaseManifest } from '../frontend/release-manifest.mjs';
import { build } from '../frontend/scripts/build.mjs';
import { checkRelease } from './check-release.mjs';

const SHA = 'a'.repeat(40);
const OLD = 'b'.repeat(40);
const frontend = 'https://lexara.example.test';
const backend = 'https://api.example.test';

function fixture(front, api, requests = []) {
  return (url, options) => {
    requests.push({ url: url.href, options });
    return url.origin === frontend ? front() : api();
  };
}

test('verifies two exact revisions and healthy API using unauthenticated GETs only', async () => {
  const requests = [];
  const result = await checkRelease({
    expected: SHA, frontend, backend, fetcher: fixture(
      () => Response.json({ revision: SHA }), () => Response.json({ revision: SHA, status: 'ok', db: 'ok' }), requests,
    ),
  });
  assert.equal(result.every(probe => probe.ok), true);
  assert.deepEqual(requests.map(({ url }) => url), [`${frontend}/release.json`, `${backend}/health`]);
  for (const { options } of requests) {
    assert.equal(options.method, 'GET');
    assert.equal(options.credentials, 'omit');
    assert.equal(options.redirect, 'error');
    assert.deepEqual(options.headers, { Accept: 'application/json' });
  }
});

test('reports stale alias and fails even if the exact API revision is deployed but degraded', async () => {
  const result = await checkRelease({
    expected: SHA, frontend, backend, fetcher: fixture(
      () => Response.json({ revision: OLD }), () => Response.json({ revision: SHA, status: 'degraded', db: 'error' }),
    ),
  });
  assert.deepEqual(result.map(probe => probe.ok), [false, false]);
  assert.match(result[0].detail, new RegExp(OLD));
  assert.match(result[1].detail, /not healthy/);
});

test('unknown revisions and SPA HTML do not count as releases', async () => {
  const result = await checkRelease({
    expected: SHA, frontend, backend, fetcher: fixture(
      () => new Response('<html>SPA</html>', { headers: { 'content-type': 'text/html' } }),
      () => Response.json({ revision: null, status: 'ok', db: 'ok' }),
    ),
  });
  assert.deepEqual(result.map(probe => probe.ok), [false, false]);
  assert.match(result[0].detail, /Expected JSON/);
  assert.match(result[1].detail, /unknown/);
});

test('real loopback probes accept JSON, refuse redirects, and reject SPA HTML', async () => {
  let mode = 'json';
  const requests = [];
  const server = createServer((req, res) => {
    requests.push([req.method, req.url, req.headers.authorization, req.headers.cookie]);
    if (req.url === '/release.json' && mode === 'redirect') {
      res.writeHead(302, { location: '/redirect-target' }).end();
    } else if (req.url === '/release.json' && mode === 'html') {
      res.writeHead(200, { 'content-type': 'text/html' }).end('<html>SPA</html>');
    } else {
      const payload = req.url === '/health'
        ? { revision: SHA, status: 'ok', db: 'ok' }
        : { revision: SHA };
      res.writeHead(200, { 'content-type': 'application/json; charset=utf-8' }).end(JSON.stringify(payload));
    }
  });
  try {
    await new Promise((resolve, reject) => {
      server.once('error', reject);
      server.listen(0, '127.0.0.1', resolve);
    });
    const origin = `http://127.0.0.1:${server.address().port}`;
    const check = () => checkRelease({ expected: SHA, frontend: origin, backend: origin, timeoutMs: 5_000 });
    assert.deepEqual((await check()).map(probe => probe.ok), [true, true]);
    mode = 'redirect';
    const redirected = await check();
    assert.deepEqual(redirected.map(probe => probe.ok), [false, true]);
    assert.match(redirected[0].detail, /redirected/);
    mode = 'html';
    const html = await check();
    assert.deepEqual(html.map(probe => probe.ok), [false, true]);
    assert.match(html[0].detail, /Expected JSON/);
    assert.deepEqual(requests.map(([, path]) => path).sort(), [
      '/health', '/health', '/health', '/release.json', '/release.json', '/release.json',
    ]);
    for (const [method, , authorization, cookie] of requests) {
      assert.deepEqual([method, authorization, cookie], ['GET', undefined, undefined]);
    }
  } finally {
    await new Promise(resolve => server.close(resolve));
  }
});

test('invalid origins or short SHAs never send requests', async () => {
  const fetcher = () => assert.fail('unexpected request');
  await assert.rejects(checkRelease({ expected: SHA.slice(0, 7), fetcher }), /full 40-character/);
  await assert.rejects(checkRelease({ expected: SHA, frontend: 'https://name:password@example.test/', fetcher }), /no path, query or credentials/);
});

test('manifest emits exactly one validated revision or an explicitly unknown revision', () => {
  for (const [raw, expected] of [[` ${SHA.toUpperCase()} `, SHA], ['not-a-sha', null], ['0'.repeat(40), null]]) {
    const files = [];
    releaseManifest(raw).generateBundle.call({ emitFile: file => files.push(file) });
    assert.deepEqual(files, [{ type: 'asset', fileName: 'release.json', source: JSON.stringify({ revision: expected }) + '\n' }]);
  }
});

test('build discards an old manifest before Vite and removes a partial one on failure', () => {
  const directory = mkdtempSync(join(tmpdir(), 'lexara-release-test-'));
  const manifest = join(directory, 'dist', 'release.json');
  try {
    mkdirSync(join(directory, 'dist'));
    writeFileSync(manifest, OLD);
    assert.equal(build({ directory, spawn() {
      assert.equal(existsSync(manifest), false);
      writeFileSync(manifest, 'partial');
      return { status: 1 };
    } }), 1);
    assert.equal(existsSync(manifest), false);
    assert.equal(build({ directory, spawn() {
      writeFileSync(manifest, SHA);
      return { status: 0 };
    } }), 0);
    assert.equal(readFileSync(manifest, 'utf8'), SHA);
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
});
