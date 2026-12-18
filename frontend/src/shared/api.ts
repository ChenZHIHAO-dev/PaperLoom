export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public code?: string,
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const res = await fetch(`/api/v1${path}`, {
    credentials: "same-origin",
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  if (!res.ok) {
    let detail = "";
    let code: string | undefined;
    try {
      const body = await res.json();
      if (typeof body?.detail?.code === "string") code = body.detail.code;
      detail =
        typeof body.detail === "string"
          ? body.detail
          : body.detail?.message || body.detail?.title || body.message || "";
    } catch {
      /* use status */
    }
    throw new ApiError(res.status, detail || `Request failed (${res.status})`, code);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}
