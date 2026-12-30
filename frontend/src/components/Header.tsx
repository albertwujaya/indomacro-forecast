import {
  Activity,
  BarChart3,
  Database,
  Moon,
  RefreshCw,
  Sliders,
  Sun,
} from 'lucide-react';
import type { DatasetSummary, LiveFxSpotResponse } from '../types/macro';

export type ActiveTab = 'overview' | 'diagnostics' | 'simulator' | 'data';

interface HeaderProps {
  activeTab: ActiveTab;
  onTabChange: (tab: ActiveTab) => void;
  datasets: DatasetSummary[];
  selectedDatasetId: string;
  onDatasetChange: (id: string) => void;
  onRefresh: () => void;
  refreshing: boolean;
  darkMode: boolean;
  onToggleTheme: () => void;
  liveFx: LiveFxSpotResponse | null;
}

const NAV_ITEMS: { id: ActiveTab; label: string; icon: typeof Activity }[] = [
  { id: 'overview', label: 'Executive Overview', icon: Activity },
  { id: 'diagnostics', label: 'Model Diagnostics', icon: BarChart3 },
  { id: 'simulator', label: 'What-If Lab', icon: Sliders },
  { id: 'data', label: 'Data & Upload', icon: Database },
];

export function Header({
  activeTab,
  onTabChange,
  datasets,
  selectedDatasetId,
  onDatasetChange,
  onRefresh,
  refreshing,
  darkMode,
  onToggleTheme,
  liveFx,
}: HeaderProps) {
  return (
    <header className="sticky top-0 z-30 border-b border-[var(--border-hairline)] bg-[var(--bg-surface)]/90 backdrop-blur-md">
      {/* Subtle Indonesian Sovereign Crimson top accent rule */}
      <div className="h-[2.5px] w-full bg-gradient-to-r from-[#c83e3b] via-[#e0524f] to-teal-500" />

      <div className="mx-auto max-w-[1400px] px-4 sm:px-6 lg:px-8">
        <div className="flex flex-wrap items-center justify-between gap-4 py-3.5">
          {/* Brand Identity */}
          <div className="flex items-center gap-3.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-[#c83e3b]/30 bg-[#c83e3b]/10 text-[#c83e3b] dark:text-[#e0524f]">
              <span className="font-editorial text-xl font-bold leading-none">ID</span>
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="font-editorial text-2xl tracking-tight text-[var(--text-primary)] leading-none">
                  IndoMacro Forecast
                </h1>
                <span className="hidden sm:inline-flex items-center rounded-full border border-teal-500/30 bg-teal-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-teal-600 dark:text-teal-400">
                  IDN · Sovereign Macro
                </span>
              </div>
              <p className="text-xs text-[var(--text-muted)] mt-0.5">
                Indonesian Macroeconomic Intelligence, Walk-Forward Forecasting &amp; Scenario Simulation
              </p>
            </div>
          </div>

          {/* Right Controls: Live Spot FX Pill, Dataset Picker, Refresh, Theme */}
          <div className="flex flex-wrap items-center gap-2.5">
            {liveFx && (
              <div
                title={`Live Spot USD/IDR as of ${liveFx.as_of_date} via ${liveFx.source}${
                  liveFx.ytd_average
                    ? ` · ${liveFx.ytd_year} YTD Avg: Rp ${Math.round(liveFx.ytd_average).toLocaleString('en-US')} (${liveFx.ytd_observations} trading days)`
                    : ''
                }`}
                className="hidden xl:inline-flex items-center gap-2 rounded-lg border border-amber-500/35 bg-amber-500/10 px-2.5 py-1.5 text-[11px]"
              >
                <span className="relative flex h-2 w-2">
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-amber-400 opacity-75" />
                  <span className="relative inline-flex h-2 w-2 rounded-full bg-amber-500" />
                </span>
                <span className="font-semibold uppercase tracking-wider text-amber-600 dark:text-amber-400">
                  Spot USD/IDR
                </span>
                <span className="font-mono-num font-semibold text-[var(--text-primary)]">
                  Rp {Math.round(liveFx.spot_rate).toLocaleString('en-US')}
                </span>
                <span className="font-mono-num text-[10px] text-[var(--text-muted)]">
                  ({liveFx.as_of_date})
                </span>
              </div>
            )}

            <div className="flex items-center gap-2">
              <label
                htmlFor="dataset-selector"
                className="hidden md:inline text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)]"
              >
                Dataset
              </label>
              <select
                id="dataset-selector"
                value={selectedDatasetId}
                onChange={(e) => onDatasetChange(e.target.value)}
                className="max-w-[240px] rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-2.5 py-1.5 text-xs font-medium text-[var(--text-primary)] focus:border-teal-500 focus:outline-none"
              >
                {datasets.map((ds) => (
                  <option key={ds.dataset_id} value={ds.dataset_id}>
                    {ds.name} ({ds.start_period}–{ds.end_period})
                  </option>
                ))}
              </select>
            </div>

            <button
              type="button"
              onClick={onRefresh}
              disabled={refreshing}
              title="Re-fetch latest Indonesian indicators from World Bank Open Data API"
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] transition hover:border-teal-500/50 hover:text-teal-600 dark:hover:text-teal-400 disabled:opacity-50 cursor-pointer"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`} />
              <span className="hidden sm:inline">{refreshing ? 'Refreshing…' : 'Refresh WB'}</span>
            </button>

            <button
              type="button"
              onClick={onToggleTheme}
              aria-label="Toggle dark/light theme"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] transition hover:text-[var(--text-primary)] cursor-pointer"
            >
              {darkMode ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </div>

        {/* Navigation Tabs */}
        <nav className="-mb-px flex gap-1 overflow-x-auto" aria-label="Dashboard sections">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onTabChange(item.id)}
                className={`inline-flex items-center gap-2 whitespace-nowrap border-b-2 px-4 py-2.5 text-xs font-semibold tracking-wide transition cursor-pointer ${
                  active
                    ? 'border-teal-500 text-teal-600 dark:text-teal-400'
                    : 'border-transparent text-[var(--text-secondary)] hover:border-[var(--border-hairline)] hover:text-[var(--text-primary)]'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {item.label}
              </button>
            );
          })}
        </nav>
      </div>
    </header>
  );
}
