import { demoCampaign } from './demoCampaign';
// One best-effort landing event per page load. No cookies, storage, IDs,
// user-agent, URL paths/query/fragment, or arbitrary referrer hosts sent.
let recorded = false;
const originalLocation = typeof window === 'undefined' ? null : {
  pathname: window.location.pathname, hostname: window.location.hostname,
  search: window.location.search, hash: window.location.hash,
};
export function isPublicLanding(location, campaign = false) {
  return !!location && !campaign && location.pathname === '/' &&
    location.hostname === 'lexara-top.vercel.app' && !location.search && !location.hash;
}
const KNOWN = new Set(['github.com', 'linkedin.com', 'mail.google.com', 'google.com',
  'bing.com', 'hh.uz', 'hh.ru', 't.me', 'wellfound.com']);
export function referralSource(referrer, origin) {
  try {
    if (!referrer) return 'direct-or-unknown';
    const source = new URL(referrer);
    if (!['http:', 'https:'].includes(source.protocol) || source.origin === origin) return 'direct-or-unknown';
    const host = source.hostname.toLowerCase().replace(/^www\./, '');
    return KNOWN.has(host) ? host : 'other-external';
  } catch { return 'direct-or-unknown'; }
}

export function recordPublicLanding() {
  if (recorded || import.meta.env.VITE_VISITOR_ACTIVITY_ENABLED !== '1' ||
      !isPublicLanding(originalLocation, demoCampaign) ||
      navigator.globalPrivacyControl || navigator.doNotTrack === '1') return;
  // Admin/app/login deep links and password-reset links may use fragments/query.
  // Do not track those. Normal ordinary homepage, with optional marketing
  // parameters, remains covered only when there is no query or fragment.
  if (!isPublicLanding(window.location, demoCampaign)) return;
  recorded = true;
  void fetch('/api/visitor-activity', {
    method: 'POST',
    credentials: 'omit',
    referrerPolicy: 'origin', // keeps the Origin header without leaking path/query
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path: '/', source: referralSource(document.referrer, window.location.origin) }),
    keepalive: true,
  }).catch(() => undefined);
}
