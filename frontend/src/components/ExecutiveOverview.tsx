import { useEffect, useMemo, useState } from 'react';
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  AlertCircle,
  ArrowDownRight,
  ArrowUpRight,
  Award,
  Info,
  Sparkles,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  ForecastResponse,
  IndicatorMeta,
  LiveFxSpotResponse,
  OverviewResponse,
} from '../types/macro';
import { formatAxisTick, formatDelta, formatValue } from '../utils/format';

interface ExecutiveOverviewProps {
  datasetId: string;
  indicators: IndicatorMeta[];
  refreshToken: number;
  liveFx: LiveFxSpotResponse | null;
}

const MODEL_OPTIONS = [
  { id: 'best', label: 'Auto-Best (CV)' },
  { id: 'sarimax', label: 'SARIMAX' },
  { id: 'ets', label: 'Holt-Winters ETS' },
  { id: 'ml_lag', label: 'LightGBM + Ridge' },
];

export function ExecutiveOverview({
  datasetId,
  indicators,
  refreshToken,
  liveFx,
}: ExecutiveOverviewProps) {
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(true);
  const [overviewError, setOverviewError] = useState<string | null>(null);

  const [selectedIndicator, setSelectedIndicator] = useState<string>('gdp_growth');
  const [horizon, setHorizon] = useState<number>(5);
  const [modelId, setModelId] = useState<string>('best');

  const [forecast, setForecast] = useState<ForecastResponse | null>(null);
  const [forecastLoading, setForecastLoading] = useState(true);
  const [forecastError, setForecastError] = useState<string | null>(null);

  // Sync selectedIndicator when switching to a custom dataset with different columns
  useEffect(() => {
    if (indicators.length > 0 && !indicators.some((i) => i.key === selectedIndicator)) {
      setSelectedIndicator(indicators[0].key);
    }
  }, [indicators, selectedIndicator]);

  // Load KPI overview
  useEffect(() => {
    let cancelled = false;
    setOverviewLoading(true);
    setOverviewError(null);
    api
      .getOverview(datasetId)
      .then((res) => {
        if (!cancelled) setOverview(res);
      })
      .catch((err) => {
        if (!cancelled) setOverviewError(err instanceof Error ? err.message : 'Failed to load overview');
      })
      .finally(() => {
        if (!cancelled) setOverviewLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [datasetId, refreshToken]);

  // Load forecast chart series
  useEffect(() => {
    if (!selectedIndicator) return;
    if (indicators.length > 0 && !indicators.some((i) => i.key === selectedIndicator)) return;
    let cancelled = false;
    setForecastLoading(true);
    setForecastError(null);
    api
      .getForecast({
        indicator: selectedIndicator,
        horizon,
        model: modelId,
        datasetId,
      })
      .then((res) => {
        if (!cancelled) setForecast(res);
      })
      .catch((err) => {
        if (!cancelled) setForecastError(err instanceof Error ? err.message : 'Failed to run forecast');
      })
      .finally(() => {
        if (!cancelled) setForecastLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [datasetId, selectedIndicator, horizon, modelId, refreshToken, indicators]);

  const chartData = useMemo(() => {
    if (!forecast) return [];
    return forecast.series.map((pt) => ({
      period: pt.period,
      actual: pt.actual,
      forecast: pt.forecast,
      band95:
        pt.lower_95 !== null && pt.upper_95 !== null ? [pt.lower_95, pt.upper_95] : null,
      band80:
        pt.lower_80 !== null && pt.upper_80 !== null ? [pt.lower_80, pt.upper_80] : null,
      lower_80: pt.lower_80,
      upper_80: pt.upper_80,
      lower_95: pt.lower_95,
      upper_95: pt.upper_95,
    }));
  }, [forecast]);

  const forecastOriginPeriod = useMemo(() => {
    if (!forecast) return undefined;
    const actuals = forecast.series.filter((p) => p.actual !== null);
    return actuals.length > 0 ? actuals[actuals.length - 1].period : undefined;
  }, [forecast]);

  const futureRows = useMemo(() => {
    if (!forecast) return [];
    return forecast.series.filter((p) => p.actual === null);
  }, [forecast]);

  const horizonLabelUnit =
    forecast?.frequency === 'quarterly' ? 'Q' : forecast?.frequency === 'monthly' ? 'M' : 'Y';

  return (
    <div className="space-y-8">
      {/* Section Header */}
      <div className="flex flex-col gap-1 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-teal-600 dark:text-teal-400">
            Executive Brief
          </span>
          <h2 className="font-editorial text-3xl sm:text-4xl text-[var(--text-primary)] leading-tight">
            Indonesia Macroeconomic Pulse &amp; Horizon Outlook
          </h2>
        </div>
        {overview && (
          <p className="text-xs text-[var(--text-muted)] font-mono-num">
            Coverage: {overview.dataset.start_period} → {overview.dataset.end_period} ({overview.dataset.row_count}{' '}
            {overview.dataset.frequency} periods)
          </p>
        )}
      </div>

      {/* KPI Summary Grid */}
      {overviewError ? (
        <div className="surface-card flex items-center gap-3 rounded-xl p-4 text-sm text-rose-500">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{overviewError}</span>
        </div>
      ) : overviewLoading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, idx) => (
            <div
              key={idx}
              className="surface-card h-36 animate-pulse rounded-xl p-5"
            >
              <div className="h-3 w-28 rounded bg-[var(--border-hairline)]" />
              <div className="mt-4 h-7 w-24 rounded bg-[var(--border-hairline)]" />
              <div className="mt-4 h-3 w-40 rounded bg-[var(--border-hairline)]" />
            </div>
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {overview?.kpis.map((kpi) => {
            const isSelected = kpi.indicator.key === selectedIndicator;
            const deltaVal = kpi.yoy_delta ?? 0;
            const isFavorable = kpi.indicator.higher_is_better ? deltaVal >= 0 : deltaVal <= 0;

            return (
              <button
                key={kpi.indicator.key}
                type="button"
                onClick={() => setSelectedIndicator(kpi.indicator.key)}
                className={`surface-card group relative rounded-xl p-5 text-left transition cursor-pointer ${
                  isSelected
                    ? 'ring-2 ring-teal-500/80 border-teal-500/60'
                    : 'hover:border-teal-500/40'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                      {kpi.indicator.category}
                    </p>
                    <h3 className="mt-0.5 text-sm font-semibold text-[var(--text-primary)] group-hover:text-teal-600 dark:group-hover:text-teal-400 transition">
                      {kpi.indicator.short_name}
                    </h3>
                  </div>
                  <span className="inline-flex items-center gap-1 rounded-md border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2 py-0.5 text-[10px] font-mono-num font-medium text-[var(--text-secondary)]">
                    <Award className="h-3 w-3 text-amber-500" />
                    {kpi.best_model_mape !== null ? `MAPE ${kpi.best_model_mape.toFixed(1)}%` : `RMSE ${kpi.best_model_rmse.toFixed(2)}`}
                  </span>
                </div>

                <div className="mt-3.5 flex items-baseline justify-between gap-3">
                  <div>
                    <div className="text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                      Actual ({kpi.latest_period})
                    </div>
                    <div className="font-mono-num text-2xl font-semibold text-[var(--text-primary)]">
                      {formatValue(kpi.latest_actual, kpi.indicator.unit, kpi.indicator.decimals)}
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="text-[10px] uppercase tracking-wider text-teal-600 dark:text-teal-400">
                      Forecast ({kpi.next_period})
                    </div>
                    <div className="font-mono-num text-lg font-semibold text-teal-600 dark:text-teal-400">
                      {formatValue(kpi.next_forecast, kpi.indicator.unit, kpi.indicator.decimals)}
                    </div>
                  </div>
                </div>

                <div className="mt-3 flex items-center justify-between border-t border-[var(--border-hairline)] pt-2.5 text-[11px]">
                  <span
                    className={`inline-flex items-center gap-0.5 font-mono-num font-medium ${
                      kpi.yoy_delta === null
                        ? 'text-[var(--text-muted)]'
                        : isFavorable
                          ? 'text-emerald-600 dark:text-emerald-400'
                          : 'text-rose-600 dark:text-rose-400'
                    }`}
                  >
                    {kpi.yoy_delta !== null &&
                      (kpi.yoy_delta >= 0 ? (
                        <ArrowUpRight className="h-3.5 w-3.5" />
                      ) : (
                        <ArrowDownRight className="h-3.5 w-3.5" />
                      ))}
                    YoY: {formatDelta(kpi.yoy_delta, kpi.indicator.unit, kpi.indicator.decimals)}
                  </span>
                  <span className="text-[var(--text-muted)] truncate max-w-[145px]" title={kpi.best_model_name}>
                    {kpi.best_model_name}
                  </span>
                </div>

                {kpi.indicator.key === 'exchange_rate' && liveFx && (
                  <div className="mt-2.5 flex flex-wrap items-center justify-between gap-1.5 rounded-lg border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-[10.5px]">
                    <span className="inline-flex items-center gap-1.5 font-semibold text-amber-600 dark:text-amber-400">
                      <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
                      Live Spot ({liveFx.as_of_date}):
                    </span>
                    <span className="font-mono-num font-semibold text-[var(--text-primary)]">
                      Rp {Math.round(liveFx.spot_rate).toLocaleString('en-US')}
                      {liveFx.ytd_average !== null && (
                        <span className="ml-1.5 font-normal text-[var(--text-secondary)]">
                          · {liveFx.ytd_year} YTD Avg Rp {Math.round(liveFx.ytd_average).toLocaleString('en-US')}
                        </span>
                      )}
                    </span>
                  </div>
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* Main Historical + Multi-Horizon Forecast Panel */}
      <div className="surface-card rounded-2xl p-5 sm:p-6">
        {/* Controls Toolbar */}
        <div className="flex flex-col gap-4 border-b border-[var(--border-hairline)] pb-5 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-editorial text-2xl text-[var(--text-primary)]">
                {forecast?.indicator.name ?? 'Macroeconomic Forecast'}
              </h3>
              {forecast?.indicator.wb_code && (
                <span className="rounded bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-[11px] text-[var(--text-muted)] border border-[var(--border-hairline)]">
                  {forecast.indicator.wb_code}
                </span>
              )}
            </div>
            <p className="mt-1 text-xs text-[var(--text-secondary)] max-w-2xl">
              {forecast?.indicator.description ??
                'Historical observations and multi-horizon forecasts with 80% and 95% confidence bands.'}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {/* Indicator selector */}
            <select
              aria-label="Select indicator"
              value={selectedIndicator}
              onChange={(e) => setSelectedIndicator(e.target.value)}
              className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] focus:border-teal-500 focus:outline-none"
            >
              {indicators.map((ind) => (
                <option key={ind.key} value={ind.key}>
                  {ind.name}
                </option>
              ))}
            </select>

            {/* Model switcher */}
            <div className="inline-flex rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] p-0.5">
              {MODEL_OPTIONS.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setModelId(m.id)}
                  className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition cursor-pointer ${
                    modelId === m.id
                      ? 'bg-[var(--bg-surface)] text-teal-600 dark:text-teal-400 shadow-xs'
                      : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>

            {/* Horizon pills */}
            <div className="inline-flex items-center rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] p-0.5">
              {[1, 2, 3, 4, 5].map((h) => (
                <button
                  key={h}
                  type="button"
                  onClick={() => setHorizon(h)}
                  className={`rounded-md px-2 py-1 font-mono-num text-[11px] font-semibold transition cursor-pointer ${
                    horizon === h
                      ? 'bg-teal-600 text-white'
                      : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  {h}
                  {horizonLabelUnit}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Chart & Schedule Grid */}
        {selectedIndicator === 'exchange_rate' && liveFx && (
          <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-500/30 bg-amber-500/8 px-4 py-3 text-xs">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
              <span className="inline-flex items-center gap-1.5 font-semibold text-amber-600 dark:text-amber-400">
                <span className="h-2 w-2 rounded-full bg-amber-500" />
                Live Market Spot ({liveFx.as_of_date}):{' '}
                <span className="font-mono-num text-[var(--text-primary)]">
                  Rp {Math.round(liveFx.spot_rate).toLocaleString('en-US')}
                </span>
              </span>
              {liveFx.ytd_average !== null && (
                <span className="font-mono-num text-[var(--text-secondary)]">
                  {liveFx.ytd_year} YTD Avg ({liveFx.ytd_observations}d):{' '}
                  <strong className="text-[var(--text-primary)]">
                    Rp {Math.round(liveFx.ytd_average).toLocaleString('en-US')}
                  </strong>
                </span>
              )}
              {liveFx.spread_vs_wb_pct !== null && liveFx.wb_latest_period && (
                <span className="font-mono-num text-rose-600 dark:text-rose-400 font-medium">
                  {liveFx.spread_vs_wb_pct > 0 ? '+' : ''}
                  {liveFx.spread_vs_wb_pct.toFixed(1)}% vs {liveFx.wb_latest_period} WB Annual Avg
                </span>
              )}
            </div>
            <span className="text-[11px] text-[var(--text-muted)]">
              Source: {liveFx.source} · Note: World Bank series plots annual period averages
            </span>
          </div>
        )}

        <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-12">
          <div className="xl:col-span-8">
            {/* Legend strip */}
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--text-secondary)]">
              <div className="flex flex-wrap items-center gap-4">
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-0.5 w-4 bg-slate-400 dark:bg-slate-200" /> Historical Actual
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-0.5 w-4 border-t-2 border-dashed border-teal-500" /> Point Forecast
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-4 rounded-xs bg-teal-500/30 border border-teal-500/40" /> 80% CI
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-4 rounded-xs bg-teal-500/12 border border-teal-500/20" /> 95% CI
                </span>
              </div>
              {forecast && (
                <span className="inline-flex items-center gap-1 text-teal-600 dark:text-teal-400 font-medium">
                  <Sparkles className="h-3.5 w-3.5" />
                  Active: {forecast.selected_model_name}
                </span>
              )}
            </div>

            {forecastError ? (
              <div className="flex h-[360px] items-center justify-center rounded-xl border border-rose-500/30 bg-rose-500/5 text-sm text-rose-500">
                {forecastError}
              </div>
            ) : forecastLoading ? (
              <div className="h-[360px] animate-pulse rounded-xl bg-[var(--bg-subtle)]" />
            ) : (
              <div className="h-[380px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={chartData} margin={{ top: 10, right: 18, left: 6, bottom: 8 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border-hairline)" vertical={false} />
                    <XAxis
                      dataKey="period"
                      tick={{ fontSize: 11, fill: 'var(--text-muted)' }}
                      axisLine={{ stroke: 'var(--border-hairline)' }}
                      tickLine={false}
                      minTickGap={24}
                    />
                    <YAxis
                      tick={{ fontSize: 11, fill: 'var(--text-muted)' }}
                      axisLine={false}
                      tickLine={false}
                      width={62}
                      tickFormatter={(v) => formatAxisTick(Number(v), forecast?.indicator.unit ?? '%')}
                    />
                    <Tooltip
                      content={({ active, payload, label }) => {
                        if (!active || !payload || payload.length === 0 || !forecast) return null;
                        const row = payload[0].payload;
                        const u = forecast.indicator.unit;
                        const d = forecast.indicator.decimals;
                        return (
                          <div className="surface-card rounded-xl p-3 text-xs shadow-xl min-w-[200px]">
                            <div className="font-mono-num font-semibold text-[var(--text-primary)] border-b border-[var(--border-hairline)] pb-1.5 mb-2">
                              Period {label}
                            </div>
                            {row.actual !== null && (
                              <div className="flex justify-between gap-4 py-0.5">
                                <span className="text-[var(--text-secondary)]">Historical Actual</span>
                                <span className="font-mono-num font-semibold text-[var(--text-primary)]">
                                  {formatValue(row.actual, u, d)}
                                </span>
                              </div>
                            )}
                            {row.forecast !== null && row.actual === null && (
                              <>
                                <div className="flex justify-between gap-4 py-0.5">
                                  <span className="text-teal-600 dark:text-teal-400 font-medium">Point Forecast</span>
                                  <span className="font-mono-num font-semibold text-teal-600 dark:text-teal-400">
                                    {formatValue(row.forecast, u, d)}
                                  </span>
                                </div>
                                <div className="flex justify-between gap-4 py-0.5 text-[11px] text-[var(--text-secondary)]">
                                  <span>80% Interval</span>
                                  <span className="font-mono-num">
                                    {formatValue(row.lower_80, u, d)} – {formatValue(row.upper_80, u, d)}
                                  </span>
                                </div>
                                <div className="flex justify-between gap-4 py-0.5 text-[11px] text-[var(--text-muted)]">
                                  <span>95% Interval</span>
                                  <span className="font-mono-num">
                                    {formatValue(row.lower_95, u, d)} – {formatValue(row.upper_95, u, d)}
                                  </span>
                                </div>
                              </>
                            )}
                          </div>
                        );
                      }}
                    />

                    {forecastOriginPeriod && (
                      <ReferenceLine
                        x={forecastOriginPeriod}
                        stroke="var(--text-muted)"
                        strokeDasharray="4 4"
                        label={{
                          value: 'Forecast Origin',
                          position: 'insideTopRight',
                          fill: 'var(--text-muted)',
                          fontSize: 10,
                        }}
                      />
                    )}

                    {selectedIndicator === 'exchange_rate' && liveFx && (
                      <ReferenceLine
                        y={liveFx.spot_rate}
                        stroke="#f59e0b"
                        strokeDasharray="4 3"
                        label={{
                          value: `Live Spot Rp ${Math.round(liveFx.spot_rate).toLocaleString('en-US')}`,
                          position: 'insideTopLeft',
                          fill: '#f59e0b',
                          fontSize: 10,
                        }}
                      />
                    )}

                    <Area
                      type="monotone"
                      dataKey="band95"
                      stroke="none"
                      fill="#14b8a6"
                      fillOpacity={0.13}
                      isAnimationActive={false}
                      connectNulls={false}
                    />
                    <Area
                      type="monotone"
                      dataKey="band80"
                      stroke="none"
                      fill="#14b8a6"
                      fillOpacity={0.26}
                      isAnimationActive={false}
                      connectNulls={false}
                    />
                    <Line
                      type="monotone"
                      dataKey="actual"
                      stroke="var(--text-primary)"
                      strokeWidth={2.2}
                      dot={false}
                      activeDot={{ r: 4, fill: 'var(--text-primary)' }}
                    />
                    <Line
                      type="monotone"
                      dataKey="forecast"
                      stroke="#14b8a6"
                      strokeWidth={2.4}
                      strokeDasharray="6 4"
                      dot={{ r: 3.5, fill: '#14b8a6', strokeWidth: 0 }}
                      activeDot={{ r: 5, fill: '#14b8a6' }}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>

          {/* Forecast Projection Schedule Table */}
          <div className="xl:col-span-4 flex flex-col justify-between gap-4">
            <div className="surface-subtle rounded-xl p-4">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-primary)]">
                Projected Path ({horizon}-Step Horizon)
              </h4>
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-[var(--border-hairline)] text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                      <th className="pb-2 font-medium">Period</th>
                      <th className="pb-2 text-right font-medium">Forecast</th>
                      <th className="pb-2 text-right font-medium">80% Band</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-hairline)] font-mono-num">
                    {futureRows.map((row) => (
                      <tr key={row.period}>
                        <td className="py-2 font-semibold text-[var(--text-primary)]">{row.period}</td>
                        <td className="py-2 text-right font-semibold text-teal-600 dark:text-teal-400">
                          {formatValue(
                            row.forecast,
                            forecast?.indicator.unit ?? '%',
                            forecast?.indicator.decimals ?? 2
                          )}
                        </td>
                        <td className="py-2 text-right text-[11px] text-[var(--text-secondary)]">
                          {formatValue(
                            row.lower_80,
                            forecast?.indicator.unit ?? '%',
                            forecast?.indicator.decimals ?? 2
                          )}{' '}
                          –{' '}
                          {formatValue(
                            row.upper_80,
                            forecast?.indicator.unit ?? '%',
                            forecast?.indicator.decimals ?? 2
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {forecast && (
              <div className="surface-subtle rounded-xl p-4 text-xs space-y-2">
                <div className="flex items-center gap-1.5 font-semibold text-[var(--text-primary)]">
                  <Info className="h-3.5 w-3.5 text-teal-500" />
                  Model Specification
                </div>
                <p className="text-[11px] leading-relaxed text-[var(--text-secondary)]">
                  <span className="font-medium text-[var(--text-primary)]">Uncertainty:</span>{' '}
                  {forecast.uncertainty_method}
                </p>
                {forecast.exogenous_features_used.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 pt-1">
                    <span className="text-[11px] text-[var(--text-muted)]">Lagged drivers:</span>
                    {forecast.exogenous_features_used.map((f) => (
                      <span
                        key={f}
                        className="rounded-md border border-[var(--border-hairline)] bg-[var(--bg-surface)] px-2 py-0.5 font-mono-num text-[10px] text-[var(--text-secondary)]"
                      >
                        {f}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
