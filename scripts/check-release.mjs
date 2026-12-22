import { pathToFileURL } from 'node:url';

const DEFAULT_FRONTEND = 'https://lexara-top.vercel.app';
const DEFAULT_BACKEND = 'https://lexara-api-ijbt.onrender.com';
const FULL_SHA = /^(?!0+$)[0-9a-f]{40}$/;

function originPath(value, path) {
  const url = new URL(value);
  const loopback = ['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname);
  if (
    (url.protocol !== 'https:' && !(url.protocol === 'http:' && loopback))
    || url.username || url.password || url.pathname !== '/' || url.search || url.hash
  ) throw new Error('Pass an HTTPS origin (HTTP allowed only on loopback), with no path, query or credentials.');
  return new URL(path, url);
}

export async function checkRelease({
  expected, frontend = DEFAULT_FRONTEND, backend = DEFAULT_BACKEND,
  fetcher = fetch, timeoutMs = 75_000,
}) {
  if (!FULL_SHA.test(expected ?? '')) throw new Error('Pass the expected full 40-character lowercase git SHA.');

  const probes = [
    ['Frontend', originPath(frontend, '/release.json')],
    ['API', originPath(backend, '/health')],
  ];
  return Promise.all(probes.map(async ([name, url]) => {
    try {
      const response = await fetcher(url, {
        method: 'GET',
        credentials: 'omit',
        redirect: 'error',
        cache: 'no-store',
        headers: { Accept: 'application/json' },
        signal: AbortSignal.timeout(timeoutMs),
      });
      if (response.status !== 200) return { name, ok: false, detail: `HTTP ${response.status}` };
      if (!/^application\/json(?:\s*;|$)/i.test(response.headers.get('content-type') ?? '')) {
        return { name, ok: false, detail: 'Expected JSON, not a fallback page.' };
      }
      const payload = await response.json();
      const revision = typeof payload?.revision === 'string' && FULL_SHA.test(payload.revision) ? payload.revision : null;
      if (!revision) return { name, ok: false, detail: 'Revision identity is unknown.' };
      if (revision !== expected) return { name, ok: false, detail: `Expected ${expected}; serving ${revision}.` };
      if (name === 'API' && (payload.status !== 'ok' || payload.db !== 'ok')) {
        return { name, ok: false, detail: `Revision ${revision} matches, but API or database is not healthy.` };
      }
      return { name, ok: true, detail: revision };
    } catch {
      // Do not echo remote bodies, redirects, secret-bearing inputs, or stack traces.
      return { name, ok: false, detail: 'Request timed out, failed, redirected, or returned invalid JSON.' };
    }
  }));
}

async function main(args) {
  if (args.length !== 1 && args.length !== 3) {
    throw new Error('Usage: node scripts/check-release.mjs <expected-sha> [<frontend-origin> <api-origin>]');
  }
  const [expected, frontend, backend] = args;
  const results = await checkRelease({ expected, frontend, backend });
  for (const result of results) {
    console.log(`${result.ok ? 'PASS' : 'FAIL'} ${result.name}: ${result.detail}`);
  }
  if (results.some(result => !result.ok)) process.exitCode = 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main(process.argv.slice(2)).catch(error => {
    console.error(error instanceof TypeError ? 'Invalid release check origins.' : error.message);
    process.exitCode = 1;
  });
}
