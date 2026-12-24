import { ArrowRight } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { fmt } from '../../utils/format';

const Skeleton = () => (
  <div className="space-y-2">
    {[1, 2, 3].map(i => (
      <div key={i} className="h-3 rounded animate-pulse" style={{ background: 'var(--border-md)' }} />
    ))}
  </div>
);

const MorososList = ({ morosos, loading, sedeId, onVerMorosos }) => {
  const navigate = useNavigate();

  if (loading) return <Skeleton />;

  if (morosos.length === 0) {
    return <p className="text-xs" style={{ color: 'var(--jet-mid)' }}>Sin morosos</p>;
  }

  const handleVerMorosos = () => {
    if (onVerMorosos) {
      onVerMorosos();
    } else {
      navigate(sedeId ? `/morosos?sede=${sedeId}` : '/morosos');
    }
  };

  return (
    <div className="flex flex-col gap-2">
      <ul className="space-y-2">
        {morosos.map(m => {
          const nombre = [m.nombre, m.apellido].filter(Boolean).join(' ') || '—';
          const key = m.cedula ?? nombre;
          return (
            <li key={key} className="flex items-center justify-between gap-2">
              <span className="text-xs truncate" title={nombre} style={{ color: 'var(--jet)' }}>
                {nombre}
              </span>
              <div className="flex items-center gap-2 flex-shrink-0">
                {m.deuda_usd != null && (
                  <span className="text-xs font-semibold tabular-nums" style={{ color: 'var(--red)' }}>
                    ${fmt(m.deuda_usd, 2)}
                  </span>
                )}
                <span className="text-[11px]" style={{ color: 'var(--jet-mid)' }}>
                  {m.grado_seccion || '—'}
                </span>
              </div>
            </li>
          );
        })}
      </ul>
      <button
        type="button"
        onClick={handleVerMorosos}
        className="flex items-center gap-1 self-end text-xs font-medium min-h-[44px] px-2 cursor-pointer transition-colors"
        style={{ color: 'var(--pb-mid)' }}
      >
        Ver morosos de la sede
        <ArrowRight size={12} aria-hidden="true" />
      </button>
    </div>
  );
};

export default MorososList;
