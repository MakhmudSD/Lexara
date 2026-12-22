import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import ResearchPage from '../pages/ResearchPage';

vi.mock('../components/WorkspaceSelector', () => ({ default: () => null }));
vi.mock('../i18n/useTranslation', () => ({ useTranslation: () => ({ t: (key) => key }) }));

afterEach(() => vi.unstubAllGlobals());

it.each([false, true])('shows terminal web-search error without retry (stream=%s)', async (stream) => {
  const message = 'Web search is temporarily unavailable. Please try again later or contact support.';
  const error = { code: 'web_search_unavailable', message };
  const encoded = new TextEncoder().encode('data: ' + JSON.stringify({ type: 'error', ...error }) + '\n\n');
  const mockFetch = vi.fn().mockResolvedValue(stream
    ? { ok: true, body: { getReader: () => ({ read: vi.fn().mockResolvedValueOnce({ done: false, value: encoded }).mockResolvedValue({ done: true }) }) } }
    : { ok: false, status: 503, json: async () => ({ error }) });
  vi.stubGlobal('fetch', mockFetch);
  render(<ResearchPage workspaceId="fixture-workspace" workspaceName="Fixture" />);
  fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Fixture research topic' } });
  fireEvent.click(screen.getByRole('button', { name: 'research_run' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(message);
  expect(screen.getByRole('textbox')).toHaveValue('Fixture research topic');
  expect(mockFetch).toHaveBeenCalledTimes(1);
});
