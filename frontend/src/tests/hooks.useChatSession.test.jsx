import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { streamChat } from '../api/chat';
import { useChatSession } from '../hooks/useChatSession';
import { useTranslation } from '../i18n/useTranslation';

vi.mock('../api/chat', () => ({ streamChat: vi.fn() }));

beforeEach(() => {
  localStorage.clear();
  vi.resetAllMocks();
});

it('shows neutral search advice when an otherwise successful request returns no passages', async () => {
  streamChat.mockImplementation(async (_workspace, _question, _history, _delta, onSources, onDone) => {
    onSources([]);
    onDone({ mode: 'retrieval' });
  });
  localStorage.setItem('authUser', JSON.stringify({ id: 'fixture-user' }));
  localStorage.setItem('lexara_sessions_fixture-user_fixture-workspace', JSON.stringify([
    { id: 'fixture-session', messages: [] },
  ]));
  const { result } = renderHook(() => {
    const { t } = useTranslation();
    return useChatSession({ workspaceId: 'fixture-workspace', t });
  });
  await waitFor(() => expect(result.current.activeSessionId).toBe('fixture-session'));
  await act(async () => result.current.sendMessage('When do travel claims expire?'));
  const answer = result.current.messages.at(-1);
  expect(answer).toMatchObject({
    role: 'assistant',
    content: 'No supporting passages found for this question. Try rephrasing it or check that the relevant document is indexed.',
    isStreaming: false,
  });
  expect(result.current.history.at(-1)).toEqual({ role: 'assistant', content: '' });
});
