import { Link } from 'react-router-dom';
import { usePageMeta } from '../components/Layout';
import { Empty, PageHead } from '../components/ui';

export function Locked({ name }: { name: string }) {
  usePageMeta([name]);
  return (
    <>
      <PageHead eyebrow="Locked" title={name} lead="This part of FinMind uses your confirmed profile." />
      <div className="card">
        <Empty icon="lock" title="Confirm your profile first"
          text="Recommendations, markets and alerts depend on your risk band and exclusions. Finish the interview and confirm your profile to unlock them."
          action={<Link className="btn primary" to="/interview">Continue the interview</Link>} />
      </div>
    </>
  );
}
