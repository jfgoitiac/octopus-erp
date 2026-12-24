import { memo } from 'react';

const KpiCard = memo(({
    icon: Icon,
    label,
    value,
    sub,
    iconBg = 'var(--pb-light)',
    iconColor = 'var(--pb)',
    badge = null,
    progress = null,
    footer = null,
    delay = 0,
}) => (
    <div
        className="rounded-[var(--radius-card)] p-3.5 sm:p-4 flex flex-col justify-between gap-2.5 anim-scale-in min-w-0 transition-shadow duration-200 hover:shadow-[var(--shadow-sm)]"
        style={{
            background: 'var(--surface)',
            border: '1px solid var(--border)',
            animationDelay: `${delay}ms`,
        }}
    >
        <div className="flex items-start justify-between gap-2">
            <span
                className="text-[11px] font-medium uppercase tracking-wider leading-tight"
                style={{ color: 'var(--jet-mid)' }}
            >
                {label}
            </span>
            {Icon && (
                <div
                    className="p-1.5 rounded-lg shrink-0"
                    style={{ background: iconBg, color: iconColor }}
                    aria-hidden="true"
                >
                    <Icon size={15} />
                </div>
            )}
        </div>

        <div className="min-w-0">
            <div className="flex flex-wrap items-baseline gap-2">
                <p
                    className="text-xl sm:text-2xl font-semibold leading-none tabular-nums truncate"
                    style={{ color: 'var(--jet)' }}
                >
                    {value}
                </p>
                {badge}
            </div>

            {progress && (
                <div className="mt-2.5">
                    <div
                        className="w-full h-1.5 rounded-full overflow-hidden"
                        style={{ background: 'var(--border)' }}
                        role="progressbar"
                        aria-valuenow={Math.round(progress.value)}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-label={progress.label || label}
                    >
                        <div
                            className="h-full rounded-full transition-all duration-300"
                            style={{
                                width: `${Math.min(Math.max(progress.value, 0), 100)}%`,
                                background: progress.color || 'var(--pb)',
                            }}
                        />
                    </div>
                </div>
            )}

            {sub && (
                <p
                    className="text-xs mt-1.5 leading-snug tabular-nums"
                    style={{ color: 'var(--jet-mid)' }}
                >
                    {sub}
                </p>
            )}
        </div>

        {footer && (
            <div
                className="pt-2 mt-0.5 flex items-center justify-between gap-2"
                style={{ borderTop: '1px solid var(--border)' }}
            >
                {footer}
            </div>
        )}
    </div>
));

KpiCard.displayName = 'KpiCard';
export default KpiCard;
