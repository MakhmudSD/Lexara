const url = new URL(window.location.href);
const rawId = url.searchParams.get('demo');
export const demoCampaign = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(rawId ?? '') ? rawId : null;
if (demoCampaign) {
  url.searchParams.delete('demo');
  window.history.replaceState(window.history.state, '', url);
}
