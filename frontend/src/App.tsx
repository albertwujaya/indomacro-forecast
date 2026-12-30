import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, CheckCircle2 } from 'lucide-react';
import { api } from './api/client';
import { DataExplorer } from './components/DataExplorer';
import { ExecutiveOverview } from './components/ExecutiveOverview';
import { Header, type ActiveTab } from './components/Header';
import { MethodologyFooter } from './components/MethodologyFooter';
import { ModelDiagnostics } from './components/ModelDiagnostics';
import { ScenarioSimulator } from './components/ScenarioSimulator';
import type { DatasetSummary, IndicatorMeta, LiveFxSpotResponse } from './types/macro';

export default function App() {
  const [darkMode, setDarkMode] = useState(true);
  const [activeTab, setActiveTab] = useState<ActiveTab>('overview');

  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [selectedDatasetId, setSelectedDatasetId] = useState<string>('default');
  const [indicators, setIndicators] = useState<IndicatorMeta[]>([]);
  const [liveFx, setLiveFx] = useState<LiveFxSpotResponse | null>(null);
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState(0);

  const [refreshing, setRefreshing] = useState(false);
  const [toast, setToast] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const [bootError, setBootError] = useState<string | null>(null);

  useEffect(() => {
    const root = document.documentElement;
    if (darkMode) {
      root.classList.add('dark');
    } else {
      root.classList.remove('dark');
    }
  }, [darkMode]);

  const loadHealthAndIndicators = useCallback(async (dsId: string) => {
    try {
      setBootError(null);
      const health = await api.getHealth();
      setDatasets(health.datasets);
      setLastUpdated(health.last_updated);
      const validId = health.datasets.some((d) => d.dataset_id === dsId) ? dsId : 'default';
      if (validId !== dsId) setSelectedDatasetId(validId);
      const inds = await api.getIndicators(validId);
      setIndicators(inds);
      api
        .getLiveFx(false)
        .then((fx) => setLiveFx(fx))
        .catch(() => {
          // Non-blocking: live FX badge is optional when offline
        });
    } catch (err) {
      setBootError(
        err instanceof Error
          ? err.message
          : 'Unable to reach IndoMacro Forecast API. Ensure FastAPI backend is running on port 8000.'
      );
    }
  }, []);

  useEffect(() => {
    loadHealthAndIndicators(selectedDatasetId);
  }, [selectedDatasetId, refreshToken, loadHealthAndIndicators]);

  const handleRefreshWorldBank = async () => {
    setRefreshing(true);
    setToast(null);
    try {
      const [res, fx] = await Promise.all([
        api.refreshData(),
        api.getLiveFx(true).catch(() => null),
      ]);
      if (fx) setLiveFx(fx);
      setToast({
        type: 'success',
        text: `${res.message} (${res.start_period}–${res.end_period}, ${res.row_count} periods).`,
      });
      setRefreshToken((t) => t + 1);
    } catch (err) {
      setToast({
        type: 'error',
        text: err instanceof Error ? err.message : 'World Bank refresh failed.',
      });
    } finally {
      setRefreshing(false);
    }
  };

  const handleDatasetUploaded = (newDatasetId: string) => {
    setSelectedDatasetId(newDatasetId);
    setRefreshToken((t) => t + 1);
    setToast({
      type: 'success',
      text: 'Custom BPS/BI dataset uploaded and activated across all forecasting views.',
    });
  };

  const activeDataset = datasets.find((d) => d.dataset_id === selectedDatasetId) ?? null;

  return (
    <div className="min-h-screen flex flex-col">
      <Header
        activeTab={activeTab}
        onTabChange={setActiveTab}
        datasets={datasets}
        selectedDatasetId={selectedDatasetId}
        onDatasetChange={setSelectedDatasetId}
        onRefresh={handleRefreshWorldBank}
        refreshing={refreshing}
        darkMode={darkMode}
        onToggleTheme={() => setDarkMode((d) => !d)}
        liveFx={liveFx}
      />

      <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-7 sm:px-6 lg:px-8">
        {toast && (
          <div
            className={`mb-6 flex items-center justify-between gap-3 rounded-xl border px-4 py-3 text-xs ${
              toast.type === 'success'
                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400'
                : 'border-rose-500/30 bg-rose-500/10 text-rose-500'
            }`}
          >
            <div className="flex items-center gap-2">
              {toast.type === 'success' ? (
                <CheckCircle2 className="h-4 w-4 shrink-0" />
              ) : (
                <AlertCircle className="h-4 w-4 shrink-0" />
              )}
              <span>{toast.text}</span>
            </div>
            <button
              type="button"
              onClick={() => setToast(null)}
              className="text-[11px] font-semibold opacity-75 hover:opacity-100 cursor-pointer"
            >
              Dismiss
            </button>
          </div>
        )}

        {bootError ? (
          <div className="surface-card rounded-2xl p-8 text-center space-y-3">
            <AlertCircle className="mx-auto h-8 w-8 text-rose-500" />
            <h2 className="font-editorial text-2xl text-[var(--text-primary)]">
              Backend Connection Unavailable
            </h2>
            <p className="text-xs text-[var(--text-secondary)] max-w-md mx-auto">{bootError}</p>
            <button
              type="button"
              onClick={() => setRefreshToken((t) => t + 1)}
              className="rounded-lg bg-teal-600 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-500 cursor-pointer"
            >
              Retry Connection
            </button>
          </div>
        ) : (
          <>
            {activeTab === 'overview' && (
              <ExecutiveOverview
                datasetId={selectedDatasetId}
                indicators={indicators}
                refreshToken={refreshToken}
                liveFx={liveFx}
              />
            )}
            {activeTab === 'diagnostics' && (
              <ModelDiagnostics
                datasetId={selectedDatasetId}
                indicators={indicators}
                refreshToken={refreshToken}
              />
            )}
            {activeTab === 'simulator' && (
              <ScenarioSimulator datasetId={selectedDatasetId} refreshToken={refreshToken} />
            )}
            {activeTab === 'data' && (
              <DataExplorer
                datasetId={selectedDatasetId}
                refreshToken={refreshToken}
                onDatasetUploaded={handleDatasetUploaded}
              />
            )}
          </>
        )}
      </main>

      <MethodologyFooter dataset={activeDataset} lastUpdated={lastUpdated} />
    </div>
  );
}
