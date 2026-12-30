export function formatValue(
  value: number | null | undefined,
  unit: string,
  decimals = 2
): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';

  if (unit === 'IDR/USD') {
    return `Rp ${Math.round(value).toLocaleString('en-US')}`;
  }
  if (unit === 'USD') {
    return `$${Math.round(value).toLocaleString('en-US')}`;
  }
  if (unit === '%' || unit === '% of GDP') {
    return `${value.toFixed(decimals)}%`;
  }
  return value.toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function formatDelta(
  delta: number | null | undefined,
  unit: string,
  decimals = 2
): string {
  if (delta === null || delta === undefined || Number.isNaN(delta)) return '—';
  const sign = delta > 0 ? '+' : '';
  if (unit === 'IDR/USD') {
    return `${sign}${Math.round(delta).toLocaleString('en-US')} IDR`;
  }
  if (unit === 'USD') {
    return `${sign}$${Math.round(delta).toLocaleString('en-US')}`;
  }
  if (unit === '%' || unit === '% of GDP') {
    return `${sign}${delta.toFixed(decimals)} pp`;
  }
  return `${sign}${delta.toFixed(decimals)}`;
}

export function formatAxisTick(value: number, unit: string): string {
  if (unit === 'IDR/USD') {
    if (Math.abs(value) >= 1000) return `${(value / 1000).toFixed(1)}k`;
    return String(Math.round(value));
  }
  if (unit === 'USD') {
    if (Math.abs(value) >= 1000) return `$${(value / 1000).toFixed(1)}k`;
    return `$${Math.round(value)}`;
  }
  if (unit === '%' || unit === '% of GDP') {
    return `${value.toFixed(1)}%`;
  }
  return value.toFixed(1);
}

export function formatTimestamp(iso: string | null | undefined): string {
  if (!iso) return 'Unknown';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('en-US', {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    timeZoneName: 'short',
  });
}
