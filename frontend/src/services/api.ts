const TOKEN_KEY = "resqswarm_token";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

export async function apiRequest<T = any>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  let res: Response | null = null;
  let lastNetworkErr: any = null;
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      res = await fetch(path, { ...options, headers });
      if (res.status >= 502 && res.status <= 504 && attempt < 2) {
        await new Promise((r) => setTimeout(r, 250 * (attempt + 1)));
        continue;
      }
      break;
    } catch (err) {
      lastNetworkErr = err;
      if (attempt < 2) {
        await new Promise((r) => setTimeout(r, 250 * (attempt + 1)));
      }
    }
  }

  if (!res) {
    throw new Error(
      lastNetworkErr?.message
        ? `Network error contacting server (${lastNetworkErr.message}). Please ensure backend is running.`
        : "Failed to fetch data from server"
    );
  }

  if (res.status === 401) {
    setStoredToken(null);
  }
  const text = await res.text();
  let parsed: any = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = { detail: text };
  }
  if (!res.ok) {
    const msg = parsed?.detail
      ? typeof parsed.detail === "string"
        ? parsed.detail
        : JSON.stringify(parsed.detail)
      : `Request failed (${res.status})`;
    throw new Error(msg);
  }
  return parsed as T;
}
