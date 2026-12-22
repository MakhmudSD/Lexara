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
