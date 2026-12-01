/**
 * Presigned storage URLs are signed for MinIO's public endpoint
 * (MINIO_PUBLIC_ENDPOINT, localhost:59000 here). Fetching them through our
 * own origin under /storage/ keeps one origin for the browser (CSP stays
 * 'self', a tunnel or another host works) while the proxy restores the
 * signed Host header, so the signature still matches.
 */
export function viaOrigin(url: string): string {
  try {
    const u = new URL(url, window.location.href);
    if (u.origin === window.location.origin) return url;
    return `/storage${u.pathname}${u.search}`;
  } catch {
    return url;
  }
}
