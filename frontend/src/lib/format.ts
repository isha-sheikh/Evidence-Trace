export function truncateHash(hash: string | null | undefined, head = 10, tail = 8): string {
  if (!hash) return "—";
  if (hash.length <= head + tail + 3) return hash;
  return `${hash.slice(0, head)}...${hash.slice(-tail)}`;
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const idx = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  const val = bytes / Math.pow(1024, idx);
  return `${val.toFixed(idx === 0 ? 0 : 2)} ${units[idx]}`;
}

const HAS_EXPLICIT_TZ_RE = /(?:Z|[+-]\d{2}(?::?\d{2})?)$/i;
const NAIVE_ISO_DATETIME_RE = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/;
const DATE_ONLY_RE = /^\d{4}-\d{2}-\d{2}$/;

/**
 * Parse a backend timestamp string into a UTC-exact JavaScript Date without double conversion.
 *
 * - Explicit 'Z' or '+HH:MM' / '-HH:MM' offsets are honored directly.
 * - Historical naive ISO timestamps ('YYYY-MM-DDTHH:MM:SS' or 'YYYY-MM-DD HH:MM:SS') from
 *   legacy/SQLite responses are treated as UTC (the backend's invariant storage convention)
 *   rather than letting JS Date parse them in local time.
 */
export function parseTimestamp(raw: string | null | undefined): Date | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;

  let normalized = trimmed;
  if (HAS_EXPLICIT_TZ_RE.test(trimmed)) {
    normalized = trimmed;
  } else if (NAIVE_ISO_DATETIME_RE.test(trimmed)) {
    normalized = `${trimmed.replace(" ", "T")}Z`;
  } else if (DATE_ONLY_RE.test(trimmed)) {
    normalized = `${trimmed}T00:00:00Z`;
  } else {
    return null;
  }

  const parsed = new Date(normalized);
  if (Number.isNaN(parsed.getTime())) {
    return null;
  }
  return parsed;
}

export interface FormatDateTimeOptions {
  locale?: string;
  timeZone?: string;
  includeTimeZoneName?: boolean;
}

export function formatDateTime(
  iso: string | null | undefined,
  options?: FormatDateTimeOptions
): string {
  if (iso === null || iso === undefined) return "—";
  const trimmed = iso.trim();
  if (!trimmed) return "—";

  const parsed = parseTimestamp(trimmed);
  if (!parsed) return "Invalid timestamp";

  try {
    const includeTz = options?.includeTimeZoneName ?? true;
    return new Intl.DateTimeFormat(options?.locale, {
      year: "numeric",
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      ...(options?.timeZone ? { timeZone: options.timeZone } : {}),
      ...(includeTz ? { timeZoneName: "short" } : {}),
    }).format(parsed);
  } catch {
    return "Invalid timestamp";
  }
}

export function getBrowserTimeZone(): string | undefined {
  try {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    return tz && tz.trim() ? tz.trim() : undefined;
  } catch {
    return undefined;
  }
}

export function appendTimezoneParams(params: URLSearchParams): URLSearchParams {
  const tz = getBrowserTimeZone();
  if (tz) {
    params.set("tz", tz);
  }
  const offsetEastMinutes = -new Date().getTimezoneOffset();
  if (Number.isFinite(offsetEastMinutes)) {
    params.set("utc_offset_minutes", String(offsetEastMinutes));
  }
  return params;
}

export function copyToClipboard(text: string): Promise<void> {
  if (navigator.clipboard) {
    return navigator.clipboard.writeText(text);
  }
  return Promise.resolve();
}
