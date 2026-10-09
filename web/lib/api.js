export async function api(path, { token, method = 'GET', body, lang = 'en' } = {}) {
  const response = await fetch(`/api${path}`, {
    method,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: 'no-store',
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof data?.detail === 'string' ? data.detail : null;
    throw new Error(detail || `${lang === 'cs' ? 'Požadavek selhal' : 'Request failed'} (${response.status})`);
  }
  return data;
}
