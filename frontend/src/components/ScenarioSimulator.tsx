import { useEffect, useState } from 'react';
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
import { AlertCircle, Flame, RotateCcw, Sparkles, TrendingDown, TrendingUp } from 'lucide-react';
import { api } from '../api/client';
import type { SimulationIndicatorResult, SimulationResponse } from '../types/macro';
import { formatAxisTick, formatDelta, formatValue } from '../utils/format';

interface ScenarioSimulatorProps {
  datasetId: string;
  refreshToken: number;
}

interface ShockState {
  preset: string | null;
  exchange_rate_shock_pct: number;
  inflation_shock_pp: number;
  export_shock_pp: number;
  fdi_shock_pp: number;
}

const PRESETS: {
  id: string;
  label: string;
  tag: string;
  desc: string;
  shocks: Omit<ShockState, 'preset'>;
}[] = [
  {
    id: 'baseline',
    label: 'Baseline',
    tag: 'Status Quo',
    desc: 'Unshocked VAR(1) equilibrium path.',
    shocks: {
      exchange_rate_shock_pct: 0,
      inflation_shock_pp: 0,
      export_shock_pp: 0,
      fdi_shock_pp: 0,
    },
  },
  {
    id: 'global_slowdown',
    label: 'Global Slowdown',
    tag: 'External Drag',
    desc: 'Exports -3.5pp, FDI -0.8pp, IDR +8% weaker.',
    shocks: {
      exchange_rate_shock_pct: 8.0,
      inflation_shock_pp: -0.4,
      export_shock_pp: -3.5,
      fdi_shock_pp: -0.8,
    },
  },
  {
    id: 'commodity_boom',
    label: 'Commodity Boom',
    tag: 'Nickel & Coal Upside',
    desc: 'Exports +4.0pp, FDI +1.0pp, IDR -6% stronger.',
    shocks: {
      exchange_rate_shock_pct: -6.0,
      inflation_shock_pp: 0.8,
      export_shock_pp: 4.0,
      fdi_shock_pp: 1.0,
    },
  },
  {
    id: 'rupiah_stress',
    label: 'Rupiah Stress',
    tag: 'FX & Rate Shock',
    desc: 'IDR +18% depreciation, CPI +2.2pp pass-through.',
    shocks: {
      exchange_rate_shock_pct: 18.0,
      inflation_shock_pp: 2.2,
      export_shock_pp: -1.0,
      fdi_shock_pp: -0.6,
    },
  },
];

function ScenarioChartCard({ result }: { result: SimulationIndicatorResult }) {
  const decimals = result.unit === 'IDR/USD' || result.unit === 'USD' ? 0 : 2;
  const forecastOrigin = result.series.filter((s) => !s.is_forecast).slice(-1)[0]?.period;

  const data = result.series.map((pt) => ({
    ...pt,
    simBand:
      pt.sim_lower_80 !== null && pt.sim_upper_80 !== null
        ? [pt.sim_lower_80, pt.sim_upper_80]
        : null,
  }));

  return (
    <div className="surface-card rounded-2xl p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h4 className="font-editorial text-xl text-[var(--text-primary)]">{result.indicator_name}</h4>
          <p className="text-[11px] text-[var(--text-muted)]">Baseline vs. Simulated Trajectory ({result.unit})</p>
        </div>
        <div className="flex items-center gap-2 font-mono-num text-xs">
          <span
            className={`inline-flex items-center gap-1 rounded-md px-2 py-1 font-semibold ${
              Math.abs(result.avg_delta) < 0.001
                ? 'bg-[var(--bg-subtle)] text-[var(--text-muted)]'
                : result.avg_delta > 0
                  ? 'bg-teal-500/15 text-teal-600 dark:text-teal-400'
                  : 'bg-rose-500/15 text-rose-600 dark:text-rose-400'
            }`}
          >
            {result.avg_delta > 0 ? (
              <TrendingUp className="h-3.5 w-3.5" />
            ) : result.avg_delta < 0 ? (
              <TrendingDown className="h-3.5 w-3.5" />
            ) : null}
            Avg Δ: {formatDelta(result.avg_delta, result.unit, decimals)}
          </span>
        </div>
      </div>

      <div className="mt-4 h-[250px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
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
              width={56}
              tickFormatter={(v) => formatAxisTick(Number(v), result.unit)}
            />
            <Tooltip
              content={({ active, payload, label }) => {
                if (!active || !payload || payload.length === 0) return null;
                const row = payload[0].payload;
                return (
                  <div className="surface-card rounded-xl p-3 text-xs shadow-xl min-w-[190px]">
                    <div className="font-mono-num font-semibold text-[var(--text-primary)] border-b border-[var(--border-hairline)] pb-1 mb-1.5">
                      {label} {row.is_forecast ? '(Projected)' : '(Actual)'}
                    </div>
                    <div className="flex justify-between gap-4 py-0.5">
                      <span className="text-[var(--text-secondary)]">Baseline</span>
                      <span className="font-mono-num font-semibold">
                        {formatValue(row.baseline, result.unit, decimals)}
                      </span>
                    </div>
                    <div className="flex justify-between gap-4 py-0.5">
                      <span className="text-amber-500 font-medium">Simulated</span>
                      <span className="font-mono-num font-semibold text-amber-500">
                        {formatValue(row.simulated, result.unit, decimals)}
                      </span>
                    </div>
                    {row.is_forecast && (
                      <div className="flex justify-between gap-4 pt-1 mt-1 border-t border-[var(--border-hairline)] text-[11px]">
                        <span className="text-[var(--text-muted)]">Scenario Impact</span>
                        <span className="font-mono-num font-semibold text-[var(--text-primary)]">
                          {formatDelta(row.delta, result.unit, decimals)}
                        </span>
                      </div>
                    )}
                  </div>
                );
              }}
            />
            {forecastOrigin && (
              <ReferenceLine x={forecastOrigin} stroke="var(--text-muted)" strokeDasharray="3 3" />
            )}
            <Area
              type="monotone"
              dataKey="simBand"
              stroke="none"
              fill="#f59e0b"
              fillOpacity={0.14}
              isAnimationActive={false}
            />
            <Line
              type="monotone"
              dataKey="baseline"
              name="Baseline"
              stroke="#14b8a6"
              strokeWidth={2.2}
              dot={{ r: 3, fill: '#14b8a6' }}
            />
            <Line
              type="monotone"
              dataKey="simulated"
              name="Simulated Scenario"
              stroke="#f59e0b"
              strokeWidth={2.4}
              strokeDasharray="6 3"
              dot={{ r: 3.5, fill: '#f59e0b' }}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export function ScenarioSimulator({ datasetId, refreshToken }: ScenarioSimulatorProps) {
  const [horizon, setHorizon] = useState<number>(5);
  const [shocks, setShocks] = useState<ShockState>({
    preset: 'global_slowdown',
    exchange_rate_shock_pct: 8.0,
    inflation_shock_pp: -0.4,
    export_shock_pp: -3.5,
    fdi_shock_pp: -0.8,
  });

  const [sim, setSim] = useState<SimulationResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const timer = setTimeout(() => {
      setLoading(true);
      setError(null);
      api
        .simulate({
          dataset_id: datasetId,
          horizon,
          preset: shocks.preset,
          exchange_rate_shock_pct: shocks.exchange_rate_shock_pct,
          inflation_shock_pp: shocks.inflation_shock_pp,
          export_shock_pp: shocks.export_shock_pp,
          fdi_shock_pp: shocks.fdi_shock_pp,
        })
        .then((res) => {
          if (!cancelled) setSim(res);
        })
        .catch((err) => {
          if (!cancelled) setError(err instanceof Error ? err.message : 'Simulation failed');
        })
        .finally(() => {
          if (!cancelled) setLoading(false);
        });
    }, 120);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [datasetId, horizon, shocks, refreshToken]);

  const applyPreset = (presetId: string) => {
    const found = PRESETS.find((p) => p.id === presetId);
    if (!found) return;
    setShocks({ preset: found.id, ...found.shocks });
  };

  const updateSlider = (key: keyof Omit<ShockState, 'preset'>, value: number) => {
    setShocks((prev) => ({
      ...prev,
      preset: 'custom',
      [key]: value,
    }));
  };

  return (
    <div className="space-y-8">
      {/* Header */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-amber-500">
            Multivariate VAR(1) Policy &amp; Stress Lab
          </span>
          <h2 className="font-editorial text-3xl sm:text-4xl text-[var(--text-primary)] leading-tight">
            What-If Macroeconomic Scenario Simulator
          </h2>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-xs text-[var(--text-muted)]">Horizon:</span>
          <div className="inline-flex rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-surface)] p-0.5">
            {[1, 2, 3, 4, 5].map((h) => (
              <button
                key={h}
                type="button"
                onClick={() => setHorizon(h)}
                className={`rounded-md px-2.5 py-1 font-mono-num text-xs font-semibold transition cursor-pointer ${
                  horizon === h
                    ? 'bg-amber-500 text-slate-950'
                    : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                {h}Y
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Presets Strip */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {PRESETS.map((p) => {
          const active = shocks.preset === p.id;
          return (
            <button
              key={p.id}
              type="button"
              onClick={() => applyPreset(p.id)}
              className={`surface-card rounded-xl p-4 text-left transition cursor-pointer ${
                active
                  ? 'border-amber-500/70 ring-2 ring-amber-500/30'
                  : 'hover:border-amber-500/40'
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="text-sm font-semibold text-[var(--text-primary)]">{p.label}</span>
                <span className="rounded-full bg-[var(--bg-subtle)] px-2 py-0.5 text-[10px] font-medium text-[var(--text-secondary)] border border-[var(--border-hairline)]">
                  {p.tag}
                </span>
              </div>
              <p className="mt-1.5 text-[11px] text-[var(--text-muted)]">{p.desc}</p>
            </button>
          );
        })}
      </div>

      {/* Controls + Simulation Output */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Interactive Exogenous Shock Sliders */}
        <div className="surface-card rounded-2xl p-5 lg:col-span-4 space-y-5">
          <div className="flex items-center justify-between border-b border-[var(--border-hairline)] pb-3">
            <div className="flex items-center gap-2">
              <Flame className="h-4 w-4 text-amber-500" />
              <h3 className="text-sm font-semibold text-[var(--text-primary)]">Exogenous Macro Shocks</h3>
            </div>
            <button
              type="button"
              onClick={() => applyPreset('baseline')}
              className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--text-muted)] hover:text-teal-500 cursor-pointer"
            >
              <RotateCcw className="h-3 w-3" /> Reset
            </button>
          </div>

          {/* Slider 1: USD/IDR */}
          <div className="space-y-1.5">
            <div className="flex justify-between text-xs">
              <span className="font-medium text-[var(--text-primary)]">USD/IDR Exchange Rate Shock</span>
              <span className="font-mono-num font-semibold text-amber-500">
                {shocks.exchange_rate_shock_pct > 0 ? '+' : ''}
                {shocks.exchange_rate_shock_pct.toFixed(1)}%
              </span>
            </div>
            <input
              type="range"
              min={-25}
              max={35}
              step={0.5}
              value={shocks.exchange_rate_shock_pct}
              onChange={(e) => updateSlider('exchange_rate_shock_pct', Number(e.target.value))}
              className="macro-slider"
            />
            <div className="flex justify-between text-[10px] text-[var(--text-muted)]">
              <span>-25% (Rupiah rally)</span>
              <span>+35% (Rupiah depreciation)</span>
            </div>
          </div>

          {/* Slider 2: Inflation */}
          <div className="space-y-1.5">
            <div className="flex justify-between text-xs">
              <span className="font-medium text-[var(--text-primary)]">CPI Inflation Pressure</span>
              <span className="font-mono-num font-semibold text-amber-500">
                {shocks.inflation_shock_pp > 0 ? '+' : ''}
                {shocks.inflation_shock_pp.toFixed(1)} pp
              </span>
            </div>
            <input
              type="range"
              min={-4}
              max={8}
              step={0.2}
              value={shocks.inflation_shock_pp}
              onChange={(e) => updateSlider('inflation_shock_pp', Number(e.target.value))}
              className="macro-slider"
            />
            <div className="flex justify-between text-[10px] text-[var(--text-muted)]">
              <span>-4.0 pp (Disinflation)</span>
              <span>+8.0 pp (Supply shock)</span>
            </div>
          </div>

          {/* Slider 3: Exports */}
          <div className="space-y-1.5">
            <div className="flex justify-between text-xs">
              <span className="font-medium text-[var(--text-primary)]">Global Export Demand Shock</span>
              <span className="font-mono-num font-semibold text-amber-500">
                {shocks.export_shock_pp > 0 ? '+' : ''}
                {shocks.export_shock_pp.toFixed(1)} pp GDP
              </span>
            </div>
            <input
              type="range"
              min={-8}
              max={8}
              step={0.5}
              value={shocks.export_shock_pp}
              onChange={(e) => updateSlider('export_shock_pp', Number(e.target.value))}
              className="macro-slider"
            />
            <div className="flex justify-between text-[10px] text-[var(--text-muted)]">
              <span>-8.0 pp (Trade contraction)</span>
              <span>+8.0 pp (Export surge)</span>
            </div>
          </div>

          {/* Slider 4: FDI */}
          <div className="space-y-1.5">
            <div className="flex justify-between text-xs">
              <span className="font-medium text-[var(--text-primary)]">FDI Net Inflows Shock</span>
              <span className="font-mono-num font-semibold text-amber-500">
                {shocks.fdi_shock_pp > 0 ? '+' : ''}
                {shocks.fdi_shock_pp.toFixed(1)} pp GDP
              </span>
            </div>
            <input
              type="range"
              min={-2.5}
              max={4}
              step={0.1}
              value={shocks.fdi_shock_pp}
              onChange={(e) => updateSlider('fdi_shock_pp', Number(e.target.value))}
              className="macro-slider"
            />
            <div className="flex justify-between text-[10px] text-[var(--text-muted)]">
              <span>-2.5 pp (Capital outflow)</span>
              <span>+4.0 pp (Downstreaming boom)</span>
            </div>
          </div>

          {/* Narrative Summary */}
          {sim && (
            <div className="surface-subtle rounded-xl p-3.5 text-xs space-y-1.5">
              <div className="flex items-center gap-1.5 font-semibold text-teal-600 dark:text-teal-400">
                <Sparkles className="h-3.5 w-3.5" />
                VAR Transmission Summary
              </div>
              <p className="leading-relaxed text-[var(--text-secondary)]">{sim.narrative}</p>
              <p className="font-mono-num text-[10px] text-[var(--text-muted)] pt-1">
                Engine: {sim.model_used}
              </p>
            </div>
          )}
        </div>

        {/* Comparison Charts */}
        <div className="lg:col-span-8 space-y-5">
          {error ? (
            <div className="surface-card flex items-center gap-2 rounded-2xl p-6 text-sm text-rose-500">
              <AlertCircle className="h-4 w-4" />
              {error}
            </div>
          ) : loading && !sim ? (
            <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
              {Array.from({ length: 4 }).map((_, i) => (
                <div key={i} className="surface-card h-72 animate-pulse rounded-2xl" />
              ))}
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
              {sim?.results.slice(0, 4).map((res) => (
                <ScenarioChartCard key={res.indicator_key} result={res} />
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
