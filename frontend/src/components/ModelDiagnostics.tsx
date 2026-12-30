import { useEffect, useMemo, useState } from 'react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertCircle, Award, CheckCircle2, Grid3x3, ShieldCheck } from 'lucide-react';
import { api } from '../api/client';
import type { BacktestResponse, CorrelationResponse, IndicatorMeta } from '../types/macro';
import { formatAxisTick, formatValue } from '../utils/format';

interface ModelDiagnosticsProps {
  datasetId: string;
  indicators: IndicatorMeta[];
  refreshToken: number;
}

const MODEL_COLORS: Record<string, string> = {
  sarimax: '#14b8a6',
  ets: '#f59e0b',
  ml_lag: '#e0524f',
};

function correlationCellStyle(val: number | null): string {
  if (val === null) return 'bg-[var(--bg-subtle)] text-[var(--text-muted)]';
  if (val >= 0.75) return 'bg-teal-600/80 text-white';
  if (val >= 0.45) return 'bg-teal-500/45 text-[var(--text-primary)]';
  if (val >= 0.2) return 'bg-teal-500/20 text-[var(--text-primary)]';
  if (val <= -0.75) return 'bg-rose-600/80 text-white';
  if (val <= -0.45) return 'bg-rose-500/45 text-[var(--text-primary)]';
  if (val <= -0.2) return 'bg-rose-500/20 text-[var(--text-primary)]';
  return 'bg-[var(--bg-subtle)] text-[var(--text-secondary)]';
}

export function ModelDiagnostics({
  datasetId,
  indicators,
  refreshToken,
}: ModelDiagnosticsProps) {
  const [selectedIndicator, setSelectedIndicator] = useState<string>('gdp_growth');
  const [backtest, setBacktest] = useState<BacktestResponse | null>(null);
  const [btLoading, setBtLoading] = useState(true);
  const [btError, setBtError] = useState<string | null>(null);

  const [corr, setCorr] = useState<CorrelationResponse | null>(null);
  const [corrLoading, setCorrLoading] = useState(true);

  useEffect(() => {
    if (indicators.length > 0 && !indicators.some((i) => i.key === selectedIndicator)) {
      setSelectedIndicator(indicators[0].key);
    }
  }, [indicators, selectedIndicator]);

  useEffect(() => {
    if (!selectedIndicator) return;
    if (indicators.length > 0 && !indicators.some((i) => i.key === selectedIndicator)) return;
    let cancelled = false;
    setBtLoading(true);
    setBtError(null);
    api
      .getBacktest(selectedIndicator, datasetId)
      .then((res) => {
        if (!cancelled) setBacktest(res);
      })
      .catch((err) => {
        if (!cancelled) setBtError(err instanceof Error ? err.message : 'Backtest failed');
      })
      .finally(() => {
        if (!cancelled) setBtLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [datasetId, selectedIndicator, refreshToken, indicators]);

  useEffect(() => {
    let cancelled = false;
    setCorrLoading(true);
    api
      .getCorrelations(datasetId)
      .then((res) => {
        if (!cancelled) setCorr(res);
      })
      .finally(() => {
        if (!cancelled) setCorrLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [datasetId, refreshToken]);

  const btChartData = useMemo(() => {
    if (!backtest) return [];
    return backtest.series.map((pt) => ({
      period: pt.period,
      actual: pt.actual,
      sarimax: pt.predictions.sarimax,
      ets: pt.predictions.ets,
      ml_lag: pt.predictions.ml_lag,
    }));
  }, [backtest]);

  return (
    <div className="space-y-8">
      {/* Section Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-teal-600 dark:text-teal-400">
            Out-of-Sample Evaluation
          </span>
          <h2 className="font-editorial text-3xl sm:text-4xl text-[var(--text-primary)] leading-tight">
            Walk-Forward Backtest &amp; Macro Correlations
          </h2>
        </div>

        <div className="flex items-center gap-2">
          <label htmlFor="diag-indicator" className="text-xs font-medium text-[var(--text-muted)]">
            Target Series:
          </label>
          <select
            id="diag-indicator"
            value={selectedIndicator}
            onChange={(e) => setSelectedIndicator(e.target.value)}
            className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] focus:border-teal-500 focus:outline-none"
          >
            {indicators.map((ind) => (
              <option key={ind.key} value={ind.key}>
                {ind.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Temporal Discipline Banner */}
      {backtest && (
        <div className="surface-subtle flex flex-wrap items-center justify-between gap-3 rounded-xl px-4 py-3 text-xs">
          <div className="flex items-center gap-2 text-[var(--text-primary)]">
            <ShieldCheck className="h-4 w-4 text-teal-500 shrink-0" />
            <span className="font-medium">{backtest.validation_method}</span>
          </div>
          <div className="flex items-center gap-4 font-mono-num text-[11px] text-[var(--text-secondary)]">
            <span>Initial Train Window: {backtest.min_train_size} periods</span>
            <span>Holdout Steps: {backtest.test_window_size}</span>
          </div>
        </div>
      )}

      {/* Backtest Chart + Metrics Side-by-Side */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div className="surface-card rounded-2xl p-5 xl:col-span-7">
          <h3 className="font-editorial text-2xl text-[var(--text-primary)]">
            Actual vs. Walk-Forward Predictions
          </h3>
          <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
            Each point is predicted strictly 1 step ahead using only historical observations available prior to that period.
          </p>

          {btError ? (
            <div className="mt-4 flex h-[320px] items-center justify-center gap-2 text-sm text-rose-500">
              <AlertCircle className="h-4 w-4" />
              {btError}
            </div>
          ) : btLoading ? (
            <div className="mt-4 h-[320px] animate-pulse rounded-xl bg-[var(--bg-subtle)]" />
          ) : (
            <div className="mt-4 h-[340px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={btChartData} margin={{ top: 10, right: 16, left: 4, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border-hairline)" vertical={false} />
                  <XAxis
                    dataKey="period"
                    tick={{ fontSize: 11, fill: 'var(--text-muted)' }}
                    axisLine={{ stroke: 'var(--border-hairline)' }}
                    tickLine={false}
                  />
                  <YAxis
                    tick={{ fontSize: 11, fill: 'var(--text-muted)' }}
                    axisLine={false}
                    tickLine={false}
                    width={60}
                    tickFormatter={(v) => formatAxisTick(Number(v), backtest?.indicator.unit ?? '%')}
                  />
                  <Tooltip
                    formatter={(value: number | string) =>
                      formatValue(
                        Number(value),
                        backtest?.indicator.unit ?? '%',
                        backtest?.indicator.decimals ?? 2
                      )
                    }
                    contentStyle={{
                      backgroundColor: 'var(--bg-surface)',
                      borderColor: 'var(--border-hairline)',
                      borderRadius: '0.75rem',
                      fontSize: '12px',
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: '11px' }} />
                  <Line
                    type="monotone"
                    dataKey="actual"
                    name="Actual Observed"
                    stroke="var(--text-primary)"
                    strokeWidth={2.8}
                    dot={{ r: 4, fill: 'var(--text-primary)' }}
                  />
                  <Line
                    type="monotone"
                    dataKey="sarimax"
                    name="SARIMAX (Auto-AIC)"
                    stroke={MODEL_COLORS.sarimax}
                    strokeWidth={2}
                    strokeDasharray="5 3"
                    dot={{ r: 3 }}
                  />
                  <Line
                    type="monotone"
                    dataKey="ets"
                    name="Holt-Winters (ETS)"
                    stroke={MODEL_COLORS.ets}
                    strokeWidth={2}
                    strokeDasharray="3 3"
                    dot={{ r: 3 }}
                  />
                  <Line
                    type="monotone"
                    dataKey="ml_lag"
                    name="LightGBM + Ridge ML"
                    stroke={MODEL_COLORS.ml_lag}
                    strokeWidth={2}
                    dot={{ r: 3 }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        {/* Metrics Leaderboard Table */}
        <div className="surface-card rounded-2xl p-5 xl:col-span-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between">
              <h3 className="font-editorial text-2xl text-[var(--text-primary)]">
                Model Accuracy Leaderboard
              </h3>
              <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                Ranked by RMSE
              </span>
            </div>
            <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
              Holdout accuracy for <span className="font-medium text-[var(--text-primary)]">{backtest?.indicator.short_name}</span>.
            </p>

            <div className="mt-4 space-y-3">
              {btLoading
                ? Array.from({ length: 3 }).map((_, idx) => (
                    <div key={idx} className="h-24 animate-pulse rounded-xl bg-[var(--bg-subtle)]" />
                  ))
                : backtest?.metrics.map((m, idx) => {
                    const isBest = m.model_id === backtest.best_model_id;
                    return (
                      <div
                        key={m.model_id}
                        className={`rounded-xl border p-3.5 transition ${
                          isBest
                            ? 'border-teal-500/60 bg-teal-500/8'
                            : 'border-[var(--border-hairline)] bg-[var(--bg-subtle)]'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span
                              className="h-2.5 w-2.5 rounded-full"
                              style={{ backgroundColor: MODEL_COLORS[m.model_id] ?? '#14b8a6' }}
                            />
                            <span className="text-sm font-semibold text-[var(--text-primary)]">
                              {m.model_name}
                            </span>
                          </div>
                          {isBest ? (
                            <span className="inline-flex items-center gap-1 rounded-full bg-teal-600 px-2 py-0.5 text-[10px] font-semibold text-white">
                              <Award className="h-3 w-3" /> Top Performer
                            </span>
                          ) : (
                            <span className="font-mono-num text-[11px] text-[var(--text-muted)]">
                              #{idx + 1}
                            </span>
                          )}
                        </div>

                        <div className="mt-3 grid grid-cols-4 gap-2 text-center">
                          <div className="rounded-lg bg-[var(--bg-surface)] px-2 py-1.5 border border-[var(--border-hairline)]">
                            <div className="text-[9px] uppercase tracking-wider text-[var(--text-muted)]">RMSE</div>
                            <div className="font-mono-num text-xs font-semibold text-[var(--text-primary)]">
                              {m.rmse.toFixed(2)}
                            </div>
                          </div>
                          <div className="rounded-lg bg-[var(--bg-surface)] px-2 py-1.5 border border-[var(--border-hairline)]">
                            <div className="text-[9px] uppercase tracking-wider text-[var(--text-muted)]">MAE</div>
                            <div className="font-mono-num text-xs font-semibold text-[var(--text-primary)]">
                              {m.mae.toFixed(2)}
                            </div>
                          </div>
                          <div className="rounded-lg bg-[var(--bg-surface)] px-2 py-1.5 border border-[var(--border-hairline)]">
                            <div className="text-[9px] uppercase tracking-wider text-[var(--text-muted)]">MAPE</div>
                            <div className="font-mono-num text-xs font-semibold text-[var(--text-primary)]">
                              {m.mape !== null ? `${m.mape.toFixed(1)}%` : '—'}
                            </div>
                          </div>
                          <div className="rounded-lg bg-[var(--bg-surface)] px-2 py-1.5 border border-[var(--border-hairline)]">
                            <div className="text-[9px] uppercase tracking-wider text-[var(--text-muted)]">Dir. Acc</div>
                            <div className="font-mono-num text-xs font-semibold text-[var(--text-primary)]">
                              {m.directional_accuracy !== null ? `${m.directional_accuracy.toFixed(0)}%` : '—'}
                            </div>
                          </div>
                        </div>

                        <p className="mt-2 font-mono-num text-[10px] text-[var(--text-muted)] truncate" title={m.notes}>
                          Spec: {m.notes}
                        </p>
                      </div>
                    );
                  })}
            </div>
          </div>

          <div className="mt-4 flex items-center gap-2 text-[11px] text-[var(--text-muted)]">
            <CheckCircle2 className="h-3.5 w-3.5 text-teal-500 shrink-0" />
            <span>Auto-Best mode automatically deploys the top RMSE performer for each indicator.</span>
          </div>
        </div>
      </div>

      {/* Cross-Indicator Correlation Matrix / Heatmap */}
      <div className="surface-card rounded-2xl p-5 sm:p-6">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <Grid3x3 className="h-4 w-4 text-teal-500" />
              <h3 className="font-editorial text-2xl text-[var(--text-primary)]">
                Cross-Indicator Macro Correlation Matrix
              </h3>
            </div>
            <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
              Pairwise Pearson correlation (r) across {corr?.sample_size ?? '—'} historical periods — revealing structural linkages in Indonesia&apos;s macroeconomy.
            </p>
          </div>

          <div className="flex items-center gap-2 text-[10px] font-mono-num text-[var(--text-muted)]">
            <span className="inline-block h-3 w-3 rounded-xs bg-rose-600/80" /> -1.0
            <span className="inline-block h-3 w-3 rounded-xs bg-[var(--bg-subtle)] border border-[var(--border-hairline)]" /> 0.0
            <span className="inline-block h-3 w-3 rounded-xs bg-teal-600/80" /> +1.0
          </div>
        </div>

        {corrLoading ? (
          <div className="mt-4 h-64 animate-pulse rounded-xl bg-[var(--bg-subtle)]" />
        ) : corr ? (
          <div className="mt-5 overflow-x-auto">
            <table className="w-full border-separate border-spacing-1 text-xs">
              <thead>
                <tr>
                  <th className="p-2 text-left text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                    Indicator
                  </th>
                  {corr.indicators.map((col) => (
                    <th
                      key={col.key}
                      className="p-1.5 text-center text-[10px] font-semibold text-[var(--text-secondary)] min-w-[74px]"
                    >
                      {col.short_name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {corr.indicators.map((rowInd, rIdx) => (
                  <tr key={rowInd.key}>
                    <td className="whitespace-nowrap pr-3 py-1.5 text-xs font-medium text-[var(--text-primary)]">
                      {rowInd.short_name}
                    </td>
                    {corr.matrix[rIdx].map((val, cIdx) => {
                      const colInd = corr.indicators[cIdx];
                      return (
                        <td key={`${rowInd.key}-${colInd.key}`} className="p-0">
                          <div
                            title={`${rowInd.name} vs ${colInd.name}: r = ${val !== null ? val.toFixed(3) : 'N/A'}`}
                            className={`flex h-10 items-center justify-center rounded-md font-mono-num text-[11px] font-semibold transition hover:scale-[1.03] ${correlationCellStyle(
                              val
                            )}`}
                          >
                            {val !== null ? val.toFixed(2) : '—'}
                          </div>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </div>
    </div>
  );
}
