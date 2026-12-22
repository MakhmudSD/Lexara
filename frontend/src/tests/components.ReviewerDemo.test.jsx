import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import ReviewerDemo, { ReviewerDemoPreview } from '../components/ReviewerDemo';

it('shows one consistent sample and opens the supporting passage by keyboard-accessible disclosure', () => {
  const { container } = render(<><ReviewerDemoPreview /><ReviewerDemo /></>);
  expect(screen.getAllByText(/30 calendar days of returning/)).toHaveLength(3);
  const trigger = screen.getByText(/Open exact passage/);
  const evidence = container.querySelector('.reviewer-demo-evidence');
  expect(evidence).not.toHaveAttribute('open');
  fireEvent.click(trigger);
  expect(evidence).toHaveAttribute('open');
  expect(evidence.querySelector('blockquote')).toHaveTextContent('Attach a receipt for any individual expense over $25.');
  expect(trigger).toHaveTextContent('travel-policy.txt · § 2');
});

it('simulates no evidence and interruption, replays to recover, and makes no fetch requests', () => {
  const fetch = vi.spyOn(globalThis, 'fetch');
  try {
    render(<ReviewerDemo />);
    fireEvent.click(screen.getByRole('button', { name: 'No matching evidence' }));
    expect(screen.getByRole('status')).toHaveTextContent('does not state a daily hotel allowance');
    expect(screen.queryByText(/Open exact passage/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Interrupted reply' }));
    expect(screen.getByRole('status')).toHaveTextContent('No answer was saved.');
    fireEvent.click(screen.getByRole('button', { name: 'Replay the successful reply' }));
    expect(screen.getByRole('status')).toHaveTextContent('30 calendar days');
    expect(fetch).not.toHaveBeenCalled();
  } finally {
    fetch.mockRestore();
  }
});
