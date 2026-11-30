/** Formats a Date as `YYYY-MM-DDTHH:mm:ssZ` (UTC, no fractional seconds). */
export function formatApiDateTimeUtc(date: Date): string {
  return date.toISOString().slice(0, 19) + 'Z';
}

/** Formats an ISO datetime as `YYYY/MM/DD` in UTC (for billing period display). */
export function formatUtcDate(iso?: string): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleDateString('ja-JP', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    timeZone: 'UTC',
  });
}
