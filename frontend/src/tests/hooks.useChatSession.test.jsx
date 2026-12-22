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

it('does not label unconfigured search as a successful search with no evidence', async () => {
  streamChat.mockImplementation(async (_workspace, _question, _history, _delta, onSources, onDone) => {
    onSources([]);
    onDone({ mode: 'retrieval', reason: 'search_not_configured' });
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
  await act(async () => result.current.sendMessage('What is the deadline?'));
  expect(result.current.error).toBe('Document search is not available. Your question was not answered.');
  expect(result.current.messages.filter(message => message.role === 'assistant')).toHaveLength(0);
  expect(result.current.history).toEqual([]);
  expect(result.current.isLoading).toBe(false);
});

it('retries a transient failure only on request and without duplicating the question or prior history', async () => {
  streamChat.mockImplementationOnce(async (_workspace, _question, _history, _delta, _sources, _done, onError) => {
    onError({ status: 503, code: 'unavailable', message: 'Service unavailable' });
  }).mockImplementationOnce(async (_workspace, _question, _history, onDelta, onSources, onDone) => {
    onDelta('One recovered answer.');
    onSources([]);
    onDone({ mode: 'rag' });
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
  await act(async () => result.current.sendMessage('What is the deadline?'));
  expect(result.current.canRetryQuestion).toBe(true);
  expect(result.current.history).toEqual([]);
  expect(streamChat).toHaveBeenCalledTimes(1);
  await act(async () => { result.current.retryQuestion(); });
  expect(streamChat.mock.calls[1].slice(0, 3)).toEqual(['fixture-workspace', 'What is the deadline?', []]);
  expect(result.current.messages.filter(m => m.role === 'user')).toHaveLength(1);
  expect(result.current.messages.at(-1).content).toBe('One recovered answer.');
  expect(result.current.canRetryQuestion).toBe(false);
});

it.each([0, 503])('provider authorization failure is terminal without losing the question (%s)', async (status) => {
  streamChat.mockImplementation(async (_workspace, _question, _history, _delta, _sources, _done, onError) => {
    onError({ status, code: 'provider_unavailable', message: 'The AI service is temporarily unavailable.' });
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
  await act(async () => result.current.sendMessage('What is the deadline?'));
  expect(result.current.error).toBe('The AI service is temporarily unavailable.');
  expect(result.current.canRetryQuestion).toBe(false);
  expect(result.current.messages.filter(m => m.role === 'user')).toHaveLength(1);
  expect(result.current.history).toEqual([]);
  expect(result.current.isLoading).toBe(false);
  expect(streamChat).toHaveBeenCalledTimes(1);
});
