import { render, screen } from '@testing-library/react';
import { NewsDirection } from './articles';

describe('NewsDirection badge', () => {
  it('shows Not analysed instead of Unknown for unanalysed articles', () => {
    render(<NewsDirection direction={null} analysisStatus="not_analyzed" />);
    expect(screen.getByText(/Not analysed/)).toBeInTheDocument();
    expect(screen.queryByText(/Unknown/)).not.toBeInTheDocument();
  });

  it('shows Not analysed when direction is null even without analysisStatus', () => {
    render(<NewsDirection direction={null} />);
    expect(screen.getByText(/Not analysed/)).toBeInTheDocument();
  });

  it('keeps Unknown for articles that were analysed and marked unclear', () => {
    render(<NewsDirection direction="unknown" analysisStatus="pending" />);
    expect(screen.getByText(/Unknown/)).toBeInTheDocument();
  });

  it('renders analysed directional badges normally', () => {
    render(<NewsDirection direction="positive" analysisStatus="not_required" />);
    expect(screen.getByText(/Positive/)).toBeInTheDocument();
  });
});
