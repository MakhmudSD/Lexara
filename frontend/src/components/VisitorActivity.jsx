export default function VisitorActivity({ data, onReload }) {
  const rows = Array.isArray(data?.rows) ? data.rows : [];
  return (
    <section className="visitor-activity-panel" aria-labelledby="visitor-activity-title">
      <div className="admin-header-row visitor-activity-heading">
        <h2 id="visitor-activity-title">Public visitor activity</h2>
        <button type="button" className="admin-tab" onClick={onReload}>Refresh</button>
      </div>
      <p>Observed anonymous homepage opens, not unique people. Time is UTC (minute rounded). Country is approximate, referral is client-reported, and masked IP prefixes represent shared networks, not identities.</p>
      {!data ? <p role="status">Visitor activity is unavailable.</p> : (
        <>
          {!data.collection_configured ? (
            <p role="status">Backend collector is not configured or is disabled. No historical visits can be recovered.</p>
          ) : (
            <div role="status">
              <p>Backend receiver is configured; current relay delivery is not verified here. A disabled relay, secret mismatch, backend outage or no visits can all produce zero records. Verify one approved synthetic visit before activation.</p>
              {data.latest_recorded_at && <p>Last accepted event (UTC): {new Date(data.latest_recorded_at).toISOString().slice(0, 16).replace('T', ' ')}. This proves an earlier receipt, not current configuration.</p>}
            </div>
          )}
          <div className="metrics-grid">
            <div className="metric-card metric-card--glass">
              <div className="metric-label">Recorded opens in the past {data.retention_days} days</div>
              <div className="metric-value">{data.total_events}</div>
            </div>
          </div>
          <p>Shows up to 100 latest records. Missing source or network information is shown as unknown. Visits can be automated. This is best-effort: a sleeping backend may miss the first opens; events are not retried. Expired rows are hidden and physically pruned on the next ingest or admin read.</p>
          {rows.length ? (
            <div className="table-container visitor-activity-table" tabIndex={0} aria-label="Scrollable visitor activity table">
              <table className="admin-table">
                <thead><tr><th scope="col">Time (UTC)</th><th scope="col">Page</th><th scope="col">Referral source</th><th scope="col">Country</th><th scope="col">Masked IP network</th></tr></thead>
                <tbody>{rows.map((row, index) => (
                  <tr key={index}>
                    <td className="mono">{new Date(row.visited_at).toISOString().slice(0, 16).replace('T', ' ')}</td>
                    <td>{row.path}</td>
                    <td>{row.source === 'direct-or-unknown' ? 'Direct / unknown' : row.source === 'other-external' ? 'Other external' : row.source}</td>
                    <td>{row.country ?? 'Unknown'}</td>
                    <td className="mono">{row.network ?? 'Unknown'}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          ) : <p role="status">No public visitor activity recorded in this period.</p>}
        </>
      )}
    </section>
  );
}
