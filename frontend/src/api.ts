import type { Session } from "./types";
const base = (import.meta.env.VITE_API_BASE_URL || "/api/v1").replace(
  /\/$/,
  "",
);
const key = "bidsure.session";
export function saved(): Session | null {
  try {
    return JSON.parse(sessionStorage.getItem(key) || "null");
  } catch {
    return null;
  }
}
export function remember(s: Session | null) {
  if (s) sessionStorage.setItem(key, JSON.stringify(s));
  else sessionStorage.removeItem(key);
}
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}
let refreshing: Promise<boolean> | undefined;
async function raw(
  path: string,
  init: RequestInit = {},
  auth = true,
  retry = true,
): Promise<Response> {
  const s = saved(),
    headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData))
    headers.set("Content-Type", "application/json");
  if (auth && s) headers.set("Authorization", "Bearer " + s.access_token);
  let res: Response;
  try {
    res = await fetch(base + path, {
      ...init,
      headers,
      signal: init.signal || AbortSignal.timeout(60000),
    });
  } catch {
    throw new ApiError(
      "Cannot reach the procurement service. Check the connection and try again.",
      0,
    );
  }
  if (res.status === 401 && auth && retry && s) {
    refreshing ??= raw(
      "/auth/refresh",
      {
        method: "POST",
        body: JSON.stringify({ refresh_token: s.refresh_token }),
      },
      false,
      false,
    )
      .then(async (r) => {
        remember(await r.json());
        return true;
      })
      .catch((error: ApiError) => {
        if (error.status === 401) {
          remember(null);
          window.dispatchEvent(new Event("session-ended"));
        }
        return false;
      })
      .finally(() => {
        refreshing = undefined;
      });
    if (await refreshing) return raw(path, init, auth, false);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = body.detail;
    throw new ApiError(
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail
              .map((x) => x.loc.slice(1).join(".") + " " + x.msg)
              .join(" · ")
          : "The request could not be completed.",
      res.status,
    );
  }
  return res;
}
export async function api<T>(
  path: string,
  method = "GET",
  data?: unknown,
  auth = true,
): Promise<T> {
  return (
    await raw(
      path,
      {
        method,
        body:
          data === undefined
            ? undefined
            : data instanceof FormData
              ? data
              : JSON.stringify(data),
      },
      auth,
    )
  ).json();
}
export async function blobFile(path: string) {
  return (await raw(path)).blob();
}
export async function download(path: string, name: string) {
  const url = URL.createObjectURL(await blobFile(path));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
