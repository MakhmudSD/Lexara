/* global process */
import { createHmac, randomUUID } from 'node:crypto';
import { isIP } from 'node:net';

// Trusted metadata is read only on the Vercel production function. Never pass
// caller headers to Render. No raw IP, URLs, cookies or identity leave this relay.
export function maskedNetwork(raw) {
  if (typeof raw !== 'string' || raw.length > 45 || raw.includes('%')) return null;
  const version = isIP(raw);
  if (version === 4) return raw.split('.').slice(0, 3).join('.') + '.0/24';
  if (version !== 6) return null;
  const value = new URL('http://[' + raw + ']').hostname.slice(1, -1);
  const [first, last] = value.split('::');
  const left = first ? first.split(':') : [];
  const right = last ? last.split(':') : [];
  const parts = last === undefined ? left : [...left, ...Array(8 - left.length - right.length).fill('0'), ...right];
  return parts.slice(0, 3).join(':') + '::/48';
}

const SOURCES = new Set([
  'direct-or-unknown', 'other-external', 'github.com', 'linkedin.com',
  'mail.google.com', 'google.com', 'bing.com', 'hh.uz', 'hh.ru', 't.me', 'wellfound.com',
]);
let minute = -1, count = 0, pending = 0;
const goodOrigin = 'https://lexara-top.vercel.app';

export default async function handler(req, res) {
  res.setHeader('Cache-Control', 'no-store');
  const done = () => res.status(204).end();
  if (req.method !== 'POST') return res.status(405).end();
  const secret = process.env.VISITOR_ACTIVITY_RELAY_SECRET;
  const backend = process.env.VISITOR_ACTIVITY_BACKEND_ORIGIN;
  if (process.env.VERCEL_ENV !== 'production' || process.env.VISITOR_ACTIVITY_COLLECT !== '1' ||
      !secret || secret.length < 32 || !backend) return done();
  if (req.headers.origin !== goodOrigin || req.headers['sec-gpc'] === '1' || req.headers.dnt === '1' || 'authorization' in req.headers || 'cookie' in req.headers) return done();
  const length = req.headers['content-length'];
  if (typeof length !== 'string' || !/^\d{1,3}$/.test(length) || Number(length) > 128 ||
      req.headers['content-type'] !== 'application/json') return done();
  let body = req.body;
  if (typeof body === 'string') {
    if (body.length > 128) return done();
    try { body = JSON.parse(body); } catch { return done(); }
  }
  if (!body || typeof body !== 'object' || Array.isArray(body) ||
      Object.keys(body).length !== 2 || body.path !== '/' || !SOURCES.has(body.source)) return done();

  const nowMinute = Math.floor(Date.now() / 60000);
  if (minute !== nowMinute) { minute = nowMinute; count = 0; }
  if (count >= 20 || pending >= 2) return done();
  count += 1;
  // Vercel documents that it overwrites forwarded IP to prevent spoofing.
  // Missing, invalid or ambiguous headers remain unknown.
  const country = req.headers['x-vercel-ip-country'];
  const event = {
    event_id: randomUUID(),
    path: '/',
    source: body.source,
    country: typeof country === 'string' && /^[A-Z]{2}$/.test(country) && !['XX', 'ZZ'].includes(country) ? country : null,
    network: maskedNetwork(req.headers['x-vercel-forwarded-for']),
  };
  const payload = JSON.stringify(event);
  const ts = String(Math.floor(Date.now() / 1000));
  const signature = createHmac('sha256', secret).update(ts + '.' + payload).digest('hex');
  pending += 1;
  try {
    const origin = new URL(backend);
    if (origin.protocol !== 'https:' || origin.username || origin.password ||
        origin.pathname !== '/' || origin.search || origin.hash) return done();
    // The receiver may be asleep (free-host cold start). This is deliberately
    // best-effort: one bounded attempt; no wake-up calls, retries or keepalive.
    // Non-2xx responses, including HMAC mismatches, are not delivery evidence.
    const receipt = await fetch(origin.origin + '/visitor-activity/ingest', {
      method: 'POST',
      redirect: 'error',
      headers: { 'Content-Type': 'application/json', 'X-Visitor-Time': ts, 'X-Visitor-Signature': signature },
      body: payload,
      signal: AbortSignal.timeout(2000),
    });
    if (receipt.status !== 204) return done();
  } catch { /* fail open; never log telemetry or retry */ }
  finally { pending -= 1; }
  return done();
}
