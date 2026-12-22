import { useEffect, useState } from 'react';
import client from '../api/client';

const endpoint = '/admin/demo-engagement';
export default function DemoEngagement() {
  const [items, setItems] = useState(null);
  const [label, setLabel] = useState('');
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);
  async function refresh() {
    try { setItems((await client.get(endpoint)).data); }
    catch { setStatus('Demo activity is unavailable.'); }
  }
  useEffect(() => {
    const controller = new AbortController();
    void client.get(endpoint, { signal: controller.signal }).then(
      ({ data }) => { if (!controller.signal.aborted) setItems(data); },
      () => { if (!controller.signal.aborted) setStatus('Demo activity is unavailable.'); },
    );
    return () => controller.abort();
  }, []);
  return <section aria-label="Demo engagement" className="admin-section">
    <h2>Demo engagement</h2>
    <p>Links expire after 30 days. Opens and successful sign-ins are events, not unique visitors. Forwarded links count toward the original label.</p>
    <form onSubmit={async (e) => {
      e.preventDefault();
      setBusy(true);
      try { await client.post(endpoint, { label }); setLabel(''); setStatus('Link created.'); await refresh(); }
      catch { setStatus('Could not create a link.'); }
      finally { setBusy(false); }
    }}>
      <label>Application label (no names or emails) <input required pattern="[a-z0-9][a-z0-9-]{0,39}" maxLength={40} value={label} onChange={e => setLabel(e.target.value)} /></label>
      <button disabled={busy} type="submit">Create link</button>
    </form>
    <p role="status">{status}</p>
    {items && <ul>{items.map(i => {
      const url = new URL('/', window.location.origin);
      url.searchParams.set('demo', i.id);
      return <li key={i.id}><b>{i.label}</b>: {i.opens} opens, {i.signins} successful sign-ins.{' '}
        <button type="button" onClick={() => void navigator.clipboard.writeText(url.toString()).then(
          () => setStatus('Link copied.'), () => setStatus('Could not copy the link.'),
        )}>Copy link</button>
      </li>;
    })}</ul>}
  </section>;
}
