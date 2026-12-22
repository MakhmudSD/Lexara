import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import ReviewerDemo, { ReviewerDemoPreview } from '../components/ReviewerDemo';
import recording from '../data/reviewer-retrieval.json';

it('renders the checked-in retrieval passage verbatim and opens the exact supporting passage', () => {
  const { container } = render(<><ReviewerDemoPreview /><ReviewerDemo /></>);
  expect(screen.getByRole('status')).toHaveTextContent('30 calendar days of returning');
  const trigger = screen.getByText(/Open exact passage/);
  const evidence = container.querySelector('.reviewer-demo-evidence');
  expect(evidence).not.toHaveAttribute('open');
  fireEvent.click(trigger);
  expect(evidence).toHaveAttribute('open');
  const sample = recording.cases.find(item => item.id === 'reviewer-answer');
  expect(evidence.querySelector('blockquote').textContent).toBe(sample.ranked[0].passage);
  expect(screen.getAllByText(sample.question)).toHaveLength(2);
  expect(trigger).toHaveTextContent('travel-policy.txt · § 2');
  expect(evidence.querySelector('time')).toBeNull();
});

it('simulates no evidence and interruption, replays to recover, and makes no fetch requests', () => {
  const fetch = vi.spyOn(globalThis, 'fetch');
  try {
    render(<ReviewerDemo />);
    fireEvent.click(screen.getByRole('button', { name: 'No matching evidence' }));
    expect(screen.getByRole('status')).toHaveTextContent('does not state a daily hotel allowance');
    expect(screen.getByText('No supporting evidence in this sample')).toBeInTheDocument();
    expect(screen.queryByText(/Open exact passage/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByText('Inspect the recorded ranking'));
    const missing = recording.cases.find(item => item.id === 'reviewer-missing');
    expect(screen.getByText(missing.ranked[0].passage)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Interrupted reply' }));
    expect(screen.getByRole('status')).toHaveTextContent('No answer was saved.');
    fireEvent.click(screen.getByRole('button', { name: 'Replay the successful reply' }));
    expect(screen.getByRole('status')).toHaveTextContent('30 calendar days');
    expect(fetch).not.toHaveBeenCalled();
  } finally {
    fetch.mockRestore();
  }
});


it('shows both actual conflicting passages and dates, without naming a winning version', () => {
  const { container } = render(<ReviewerDemo />);
  fireEvent.click(screen.getByRole('button', { name: 'Conflicting versions' }));
  expect(screen.getByRole('status')).toHaveTextContent("don't establish which version applies");
  const caseResult = recording.cases.find(item => item.id === 'reviewer-conflict');
  const cards = [...container.querySelectorAll('details.reviewer-demo-evidence')];
  expect(cards).toHaveLength(2);
  for (const [i, source] of caseResult.ranked.filter(item => caseResult.requiredPassageIds.includes(item.id)).entries()) {
    fireEvent.click(cards[i].querySelector('summary'));
    expect(cards[i]).toHaveAttribute('open');
    expect(cards[i].querySelector('blockquote').textContent).toBe(source.passage);
    expect(cards[i].querySelector('time')).toHaveAttribute('datetime', source.documentDate);
    if (source.documentDateSource === 'header') {
      expect(cards[i].querySelector('blockquote')).not.toHaveTextContent(source.documentDate);
      expect(cards[i].querySelector('.reviewer-demo-ranking-note')).toHaveTextContent(source.documentHeader);
    }
  }
});
