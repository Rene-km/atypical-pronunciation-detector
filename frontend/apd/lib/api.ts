/** Base URL of the Django API (set NEXT_PUBLIC_API_URL for non-local environments). */
export const API_ORIGIN = (process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000').replace(/\/$/, '')
export const API_URL = `${API_ORIGIN}/api/v1`

/** Turn a media path from the API (relative or absolute) into a playable URL. */
export function mediaUrl(path: string): string {
  if (/^https?:\/\//.test(path)) return path
  return `${API_ORIGIN}/${path.replace(/^\//, '')}`
}

/** fetch() wrapper that sends the auth cookie and throws on non-2xx responses. */
export async function apiFetch<T = unknown>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    credentials: 'include',
    ...init,
    headers: { 'Content-Type': 'application/json', ...init.headers },
  })
  if (!response.ok) {
    throw new Error(`Request to ${path} failed with status ${response.status}`)
  }
  return response.json() as Promise<T>
}
