// The same UI supports the local server and a portable, immutable content export.
export const isHosted = import.meta.env.VITE_STATIC_EXPORT === '1';
export function apiFetch(input, options) {
  if (!isHosted) return fetch(input, options);
  const url = new URL(input, location.origin);
  if (url.pathname === '/api/reload') return Promise.resolve(new Response('{"ok":true}', { headers: { 'Content-Type': 'application/json' } }));
  return fetch('/data' + url.pathname.slice(4) + '.json', { ...options, cache: 'no-cache' });
}
