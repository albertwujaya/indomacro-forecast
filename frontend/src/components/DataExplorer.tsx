import { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  ArrowUpDown,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Search,
  Upload,
} from 'lucide-react';
import { api } from '../api/client';
import type { DataResponse, UploadValidationReport } from '../types/macro';
import { formatValue } from '../utils/format';

interface DataExplorerProps {
  datasetId: string;
  refreshToken: number;
  onDatasetUploaded: (newDatasetId: string) => void;
}

export function DataExplorer({
  datasetId,
  refreshToken,
  onDatasetUploaded,
}: DataExplorerProps) {
  const [dataResp, setDataResp] = useState<DataResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [sortCol, setSortCol] = useState<string>('period');
  const [sortAsc, setSortAsc] = useState<boolean>(false);

  // Upload state
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [customName, setCustomName] = useState('');
  const [uploading, setUploading] = useState(false);
  const [uploadReport, setUploadReport] = useState<UploadValidationReport | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .getData(datasetId)
      .then((res) => {
        if (!cancelled) setDataResp(res);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Failed to load dataset');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [datasetId, refreshToken]);

  const filteredRows = useMemo(() => {
    if (!dataResp) return [];
    const q = search.trim().toLowerCase();
    const rows = q
      ? dataResp.records.filter((row) =>
          Object.values(row).some((val) => String(val).toLowerCase().includes(q))
        )
      : [...dataResp.records];

    rows.sort((a, b) => {
      const av = a[sortCol];
      const bv = b[sortCol];
      if (av === bv) return 0;
      if (sortCol === 'period') {
        return sortAsc
          ? String(av).localeCompare(String(bv))
          : String(bv).localeCompare(String(av));
      }
      return sortAsc ? Number(av) - Number(bv) : Number(bv) - Number(av);
    });
    return rows;
  }, [dataResp, search, sortCol, sortAsc]);

  const handleSort = (col: string) => {
    if (sortCol === col) {
      setSortAsc((prev) => !prev);
    } else {
      setSortCol(col);
      setSortAsc(col === 'period' ? false : false);
    }
  };

  const handleExportCsv = () => {
    if (!dataResp) return;
    const cols = ['period', ...dataResp.indicators.map((i) => i.key)];
    const lines = [
      cols.join(','),
      ...filteredRows.map((row) => cols.map((c) => row[c] ?? '').join(',')),
    ];
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `indomacro_${dataResp.dataset.dataset_id}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const handleFileSelected = async (file: File | null) => {
    if (!file) return;
    setUploading(true);
    setUploadError(null);
    setUploadReport(null);
    try {
      const report = await api.uploadCsv(file, customName);
      setUploadReport(report);
      setCustomName('');
      onDatasetUploaded(report.dataset.dataset_id);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'CSV validation failed');
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  return (
    <div className="space-y-8">
      <div>
        <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-teal-600 dark:text-teal-400">
          Data Pipeline &amp; Custom Ingestion
        </span>
        <h2 className="font-editorial text-3xl sm:text-4xl text-[var(--text-primary)] leading-tight">
          Historical Data Explorer &amp; BPS / Bank Indonesia CSV Upload
        </h2>
      </div>

      {/* Custom CSV Uploader + Imputation Audit */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="surface-card rounded-2xl p-5 lg:col-span-7 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h3 className="font-editorial text-2xl text-[var(--text-primary)]">
                Upload Custom BPS / Bank Indonesia CSV
              </h3>
              <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
                Upload quarterly (<code className="font-mono-num">2024-Q1</code>), monthly (
                <code className="font-mono-num">2024-06</code>), or annual (<code className="font-mono-num">2024</code>)
                macro datasets (e.g., BI-Rate, quarterly PDB, monthly IHK) and immediately run all forecasting models.
              </p>
            </div>
            <a
              href={api.templateUrl()}
              download="indomacro_bps_bi_template.csv"
              className="inline-flex items-center gap-1.5 rounded-lg border border-teal-500/40 bg-teal-500/10 px-3 py-1.5 text-xs font-semibold text-teal-600 dark:text-teal-400 hover:bg-teal-500/20 transition"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" />
              Download BPS/BI Template
            </a>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="custom-ds-name" className="block text-[11px] font-medium text-[var(--text-secondary)] mb-1">
                Dataset Label (Optional)
              </label>
              <input
                id="custom-ds-name"
                type="text"
                value={customName}
                onChange={(e) => setCustomName(e.target.value)}
                placeholder="e.g. BPS Quarterly GDP & BI-Rate"
                className="w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-3 py-2 text-xs text-[var(--text-primary)] focus:border-teal-500 focus:outline-none"
              />
            </div>

            <div className="flex items-end">
              <input
                ref={fileInputRef}
                type="file"
                accept=".csv,text/csv"
                className="hidden"
                onChange={(e) => handleFileSelected(e.target.files?.[0] ?? null)}
              />
              <button
                type="button"
                disabled={uploading}
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-teal-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-teal-500 disabled:opacity-50 cursor-pointer"
              >
                <Upload className="h-3.5 w-3.5" />
                {uploading ? 'Validating & Indexing CSV…' : 'Select & Upload CSV File'}
              </button>
            </div>
          </div>

          {uploadError && (
            <div className="flex items-start gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-500">
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold">Schema Validation Failed</div>
                <p className="mt-0.5">{uploadError}</p>
              </div>
            </div>
          )}

          {uploadReport && (
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3.5 text-xs space-y-1.5">
              <div className="flex items-center gap-2 font-semibold text-emerald-600 dark:text-emerald-400">
                <CheckCircle2 className="h-4 w-4" />
                Dataset &ldquo;{uploadReport.dataset.name}&rdquo; Validated &amp; Activated
              </div>
              <p className="text-[var(--text-secondary)]">
                Frequency: <strong className="uppercase">{uploadReport.dataset.frequency}</strong> ·{' '}
                {uploadReport.dataset.row_count} rows ({uploadReport.dataset.start_period} →{' '}
                {uploadReport.dataset.end_period}) · {uploadReport.detected_columns.length} numeric indicators ·{' '}
                {uploadReport.imputation_count} imputed cell(s).
              </p>
              {uploadReport.warnings.length > 0 && (
                <ul className="list-disc pl-4 text-[11px] text-[var(--text-muted)]">
                  {uploadReport.warnings.map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>

        {/* Imputation Transparency Log */}
        <div className="surface-card rounded-2xl p-5 lg:col-span-5 flex flex-col justify-between">
          <div>
            <h3 className="font-editorial text-2xl text-[var(--text-primary)]">
              Missing-Value Imputation Audit
            </h3>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              {dataResp?.methodology_note}
            </p>

            <div className="mt-3 max-h-36 overflow-y-auto rounded-xl border border-[var(--border-hairline)] bg-[var(--bg-subtle)] p-3 text-xs">
              {!dataResp || dataResp.imputation_log.length === 0 ? (
                <div className="flex items-center gap-2 text-emerald-600 dark:text-emerald-400">
                  <CheckCircle2 className="h-4 w-4" />
                  Zero missing values required imputation in this dataset.
                </div>
              ) : (
                <ul className="space-y-1.5 font-mono-num text-[11px]">
                  {dataResp.imputation_log.map((rec, i) => (
                    <li
                      key={`${rec.indicator}-${rec.period}-${i}`}
                      className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-hairline)] pb-1 last:border-0 last:pb-0"
                    >
                      <span className="text-[var(--text-primary)] font-semibold">
                        {rec.indicator} ({rec.period})
                      </span>
                      <span className="text-[var(--text-muted)]">{rec.method}</span>
                      <span className="text-teal-600 dark:text-teal-400">{rec.imputed_value}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Historical Data Table */}
      <div className="surface-card rounded-2xl p-5 sm:p-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between pb-4 border-b border-[var(--border-hairline)]">
          <div>
            <h3 className="font-editorial text-2xl text-[var(--text-primary)]">
              Cleaned Time-Series Table
            </h3>
            <p className="text-xs text-[var(--text-muted)]">
              Showing {filteredRows.length} of {dataResp?.records.length ?? 0} periods · Click any header to sort.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-muted)]" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter period or value…"
                className="rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] pl-8 pr-3 py-1.5 text-xs text-[var(--text-primary)] focus:border-teal-500 focus:outline-none"
              />
            </div>

            <button
              type="button"
              onClick={handleExportCsv}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border-hairline)] bg-[var(--bg-subtle)] px-3 py-1.5 text-xs font-semibold text-[var(--text-primary)] hover:border-teal-500/50 hover:text-teal-500 transition cursor-pointer"
            >
              <Download className="h-3.5 w-3.5" />
              Export CSV
            </button>
          </div>
        </div>

        {error ? (
          <div className="py-10 text-center text-sm text-rose-500">{error}</div>
        ) : loading ? (
          <div className="mt-4 h-72 animate-pulse rounded-xl bg-[var(--bg-subtle)]" />
        ) : (
          <div className="mt-4 max-h-[460px] overflow-auto">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-[var(--bg-surface)] z-10 border-b border-[var(--border-hairline)]">
                <tr>
                  <th className="py-2.5 pr-4 font-semibold text-[var(--text-secondary)]">
                    <button
                      type="button"
                      onClick={() => handleSort('period')}
                      className="inline-flex items-center gap-1 uppercase tracking-wider text-[10px] hover:text-teal-500 cursor-pointer"
                    >
                      Period <ArrowUpDown className="h-3 w-3" />
                    </button>
                  </th>
                  {dataResp?.indicators.map((ind) => (
                    <th key={ind.key} className="py-2.5 px-3 text-right font-semibold text-[var(--text-secondary)]">
                      <button
                        type="button"
                        onClick={() => handleSort(ind.key)}
                        className="inline-flex items-center gap-1 uppercase tracking-wider text-[10px] hover:text-teal-500 cursor-pointer whitespace-nowrap"
                      >
                        {ind.short_name} <ArrowUpDown className="h-3 w-3" />
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-hairline)] font-mono-num">
                {filteredRows.map((row) => (
                  <tr key={String(row.period)} className="hover:bg-[var(--bg-subtle)]/70 transition">
                    <td className="py-2.5 pr-4 font-semibold text-[var(--text-primary)] whitespace-nowrap">
                      {row.period}
                    </td>
                    {dataResp?.indicators.map((ind) => (
                      <td
                        key={`${row.period}-${ind.key}`}
                        className="py-2.5 px-3 text-right text-[var(--text-secondary)] whitespace-nowrap"
                      >
                        {formatValue(Number(row[ind.key]), ind.unit, ind.decimals)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
