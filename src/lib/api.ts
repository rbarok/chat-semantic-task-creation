/** Shared fetch helpers for backend API responses. */

export async function readError(response: Response, fallback: string): Promise<string> {
  const body = (await response.json().catch(() => null)) as { detail?: string } | null;
  return typeof body?.detail === "string" ? body.detail : fallback;
}

export async function readJson<T>(response: Response): Promise<T> {
  return (await response.json()) as T;
}
