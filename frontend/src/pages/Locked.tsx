import { Link } from 'react-router-dom';
import { usePageMeta } from '../components/Layout';
import { Empty, PageHead } from '../components/ui';
import { t, tx } from '../lib/i18n';

export function Locked({ name }: { name: string }) {
  usePageMeta([name]);
  return (
    <>
      <PageHead eyebrow={t('Locked')} title={tx(name)} lead={t('This part of FinMind uses your confirmed profile.')} />
      <div className="card">
        <Empty icon="lock" title={t('Confirm your profile first')}
          text={t('Recommendations, markets and alerts depend on your risk band and exclusions. Finish the interview and confirm your profile to unlock them.')}
          action={<Link className="btn primary" to="/interview">{t('Continue the interview')}</Link>} />
      </div>
    </>
  );
}
