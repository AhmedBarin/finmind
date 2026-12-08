import { fireEvent, render, screen } from '@testing-library/react';
import type { Evaluation, Explanation } from '../../api/types';
import { ExplanationText, FollowUps } from './RecDetail';

const explanation = (text: string, disclaimer: string): Explanation =>
  ({ summary: text, explanation: text, facts: [], limitations: [], disclaimer }) as unknown as Explanation;

const ev = { recommendation_id: 'rec-1', result: { ticker: 'COMI.CA' } } as unknown as Evaluation;

describe('Recommendation explanation text direction', () => {
  afterEach(() => {
    localStorage.clear();
    vi.unstubAllGlobals();
  });

  it('lays out Arabic right-to-left and English left-to-right', () => {
    const { rerender } = render(<ExplanationText x={explanation('السهم في اتجاه هابط.', 'ليس نصيحة مالية.')} />);
    expect(screen.getByText('السهم في اتجاه هابط.')).toHaveClass('ar');
    rerender(<ExplanationText x={explanation('The stock is in a downtrend.', 'Not financial advice.')} />);
    expect(screen.getByText('The stock is in a downtrend.')).not.toHaveClass('ar');
    expect(screen.getByText('Not financial advice.')).not.toHaveClass('ar');
  });

  it('shows an English follow-up answer left-to-right and persists across remounts', async () => {
    // The suggested follow-ups are English, so the answer is English; it was
    // always styled as Arabic (right-aligned, punctuation on the wrong side).
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(
      explanation('Momentum needs to improve.', 'Not financial advice.'),
    ), { status: 200 })));
    const { unmount } = render(<FollowUps ev={ev} thread="rec-rec-1" />);
    fireEvent.click(screen.getByRole('button', { name: 'What would change this result?' }));
    const answer = await screen.findByText('Momentum needs to improve.');
    expect(answer.closest('.msg')).not.toHaveClass('ar');

    unmount();
    render(<FollowUps ev={ev} thread="rec-rec-1" />);
    expect(screen.getByText('Momentum needs to improve.')).toBeInTheDocument();
  });
});
