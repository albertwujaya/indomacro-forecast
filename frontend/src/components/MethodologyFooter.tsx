import { AlertTriangle, Clock, Database, ShieldCheck } from 'lucide-react';
import type { DatasetSummary } from '../types/macro';
import { formatTimestamp } from '../utils/format';

interface MethodologyFooterProps {
  dataset: DatasetSummary | null;
  lastUpdated: string | null;
}

export function MethodologyFooter({ dataset, lastUpdated }: MethodologyFooterProps) {
  return (
    <footer className="mt-14 border-t border-[var(--border-hairline)] bg-[var(--bg-surface)]">
      <div className="mx-auto max-w-[1400px] px-4 py-8 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
          <div className="space-y-2">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[var(--text-primary)]">
              <Database className="h-3.5 w-3.5 text-teal-500" />
              Data Provenance
            </div>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
              Active dataset:{' '}
              <span className="font-medium text-[var(--text-primary)]">
                {dataset ? `${dataset.name} (${dataset.source})` : 'World Bank Open Data API (IDN)'}
              </span>
              . Default indicators are ingested from World Bank Open Data (1990–latest) with local
              offline fallback and optional user-uploaded BPS / Bank Indonesia CSV series.
            </p>
            <div className="flex items-center gap-1.5 text-[11px] text-[var(--text-muted)] font-mono-num">
              <Clock className="h-3 w-3" />
              Last Updated: {formatTimestamp(lastUpdated ?? dataset?.last_updated)}
            </div>
          </div>

          <div className="space-y-2">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[var(--text-primary)]">
              <ShieldCheck className="h-3.5 w-3.5 text-teal-500" />
              Forecasting &amp; Validation Discipline
            </div>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
              All models (Auto-AIC SARIMAX with lagged exogenous drivers, state-space Holt-Winters
              ETS, and LightGBM+Ridge recursive lag ML) are benchmarked via strictly chronological
              expanding-window walk-forward validation with zero future leakage. What-If scenarios
              propagate shocks through an estimated stabilized VAR(1) system.
            </p>
          </div>

          <div className="space-y-2">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-amber-600 dark:text-amber-400">
              <AlertTriangle className="h-3.5 w-3.5" />
              Statistical Disclaimer
            </div>
            <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
              All projections, confidence intervals (80% &amp; 95%), and scenario simulations are
              data-driven statistical estimates subject to structural breaks, policy shifts, and
              external commodity or financial shocks. They are provided for analytical and
              educational purposes only and do not constitute financial, investment, or policy
              advice.
            </p>
          </div>
        </div>
      </div>
    </footer>
  );
}
