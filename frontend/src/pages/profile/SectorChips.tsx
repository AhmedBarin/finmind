/** Toggleable sector chips (preferred or excluded). */
import { sectorName } from '../../lib/domain';

export function SectorChips({ label, name, options, value, onChange, negative, error, hint }: {
  label: string; name: string; options: readonly string[]; value: string[]; onChange: (v: string[]) => void;
  negative?: boolean; error?: string; hint?: string;
}) {
  const toggle = (s: string) => onChange(value.includes(s) ? value.filter((x) => x !== s) : [...value, s]);
  return (
    <div className="field">
      <span className="flabel">{label}</span>
      {hint && <span className="hint">{hint}</span>}
      <div className="chips" data-chips={name}>
        {options.map((s) => (
          <button key={s} type="button" className={`chip${negative ? ' neg' : ''}`} aria-pressed={value.includes(s)} data-sec={s} onClick={() => toggle(s)}>{sectorName(s)}</button>
        ))}
      </div>
      {error && <span className="err">{error}</span>}
    </div>
  );
}
