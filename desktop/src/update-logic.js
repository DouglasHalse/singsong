export function canInstallUpdate({
  available = false,
  downloading = false,
  busy = false,
} = {}) {
  return Boolean(available) && !downloading && !busy;
}

export function progressPercent(progress) {
  const total = Number(progress?.contentLength) || 0;
  const chunk = Number(progress?.chunkLength) || 0;
  if (total <= 0 || chunk <= 0) return 0;
  return Math.min(100, Math.round((chunk / total) * 100));
}

export function formatBytes(value) {
  const bytes = Math.max(0, Number(value) || 0);
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
