import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import client from '../api/client';
import DemoEngagement from '../components/DemoEngagement';

vi.mock('../api/client', () => ({ default: { get: vi.fn(), post: vi.fn() } }));

beforeEach(() => vi.resetAllMocks());
afterEach(cleanup);

describe('DemoEngagement initial load', () => {
  it('shows the counts returned by the admin API', async () => {
    client.get.mockResolvedValue({ data: [{ id: 'demo-1', label: 'test-label', opens: 2, signins: 1 }] });
    render(<DemoEngagement />);
    expect(await screen.findByText('test-label')).toBeTruthy();
    expect(screen.getByRole('listitem').textContent).toContain('2 opens, 1 successful sign-ins.');
  });

  it('shows a status when the request fails', async () => {
    client.get.mockRejectedValue(new Error('offline'));
    render(<DemoEngagement />);
    expect(await screen.findByText('Demo activity is unavailable.')).toBe(screen.getByRole('status'));
  });

  it('cancels the initial request when the panel unmounts', () => {
    client.get.mockReturnValue(new Promise(() => {}));
    const { unmount } = render(<DemoEngagement />);
    expect(client.get).toHaveBeenCalledWith('/admin/demo-engagement', { signal: expect.any(AbortSignal) });
    const [, { signal }] = client.get.mock.calls[0];
    expect(signal.aborted).toBe(false);
    unmount();
    expect(signal.aborted).toBe(true);
  });
});
