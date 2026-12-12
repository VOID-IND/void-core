export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export interface ApiResponse<T> {
  success: boolean;
  data: T | null;
  error: { code: string; message: string; details?: any } | null;
  meta?: any;
}

function getTabItem(key: string): string | null {
  if (typeof window === "undefined") return null;
  const tabVal = sessionStorage.getItem(key);
  if (tabVal !== null) return tabVal;
  const sharedVal = localStorage.getItem(key);
  if (sharedVal !== null) {
    // Seed this new tab's isolated sessionStorage once
    sessionStorage.setItem(key, sharedVal);
  }
  return sharedVal;
}

function setTabItem(key: string, value: string) {
  if (typeof window === "undefined") return;
  sessionStorage.setItem(key, value);
  localStorage.setItem(key, value);
}

function removeTabItem(key: string) {
  if (typeof window === "undefined") return;
  sessionStorage.removeItem(key);
  localStorage.removeItem(key);
}

export class ApiClient {
  private static getCache = new Map<string, { data: unknown; ts: number }>();
  private static inflightGets = new Map<string, Promise<ApiResponse<unknown>>>();

  private static getCacheKey(endpoint: string): string {
    const tok = this.getToken() || "anon";
    return `${tok.slice(-12)}:${endpoint}`;
  }

  public static getCached<T>(endpoint: string, maxAgeMs = 5 * 60 * 1000): T | null {
    if (typeof window === "undefined") return null;
    const key = this.getCacheKey(endpoint);
    const mem = this.getCache.get(key);
    if (mem && Date.now() - mem.ts < maxAgeMs) {
      return mem.data as T;
    }
    try {
      const raw = sessionStorage.getItem(`void_cache:${key}`);
      if (raw) {
        const parsed = JSON.parse(raw) as { data: T; ts: number };
        if (Date.now() - parsed.ts < maxAgeMs) {
          this.getCache.set(key, parsed);
          return parsed.data;
        }
      }
    } catch {
      // Ignore storage errors
    }
    return null;
  }

  private static setCached(endpoint: string, data: unknown): void {
    if (typeof window === "undefined") return;
    const key = this.getCacheKey(endpoint);
    const entry = { data, ts: Date.now() };
    this.getCache.set(key, entry);
    try {
      sessionStorage.setItem(`void_cache:${key}`, JSON.stringify(entry));
    } catch {
      // Ignore quota errors
    }
  }

  public static invalidateCache(prefix?: string): void {
    if (typeof window === "undefined") return;
    if (!prefix) {
      this.getCache.clear();
      try {
        Object.keys(sessionStorage)
          .filter((k) => k.startsWith("void_cache:"))
          .forEach((k) => sessionStorage.removeItem(k));
      } catch {
        // Ignore
      }
      return;
    }
    for (const key of Array.from(this.getCache.keys())) {
      if (key.includes(prefix)) this.getCache.delete(key);
    }
    try {
      Object.keys(sessionStorage)
        .filter((k) => k.startsWith("void_cache:") && k.includes(prefix))
        .forEach((k) => sessionStorage.removeItem(k));
    } catch {
      // Ignore
    }
  }

  public static prefetch(endpoint: string): void {
    if (typeof window === "undefined") return;
    if (this.getCached(endpoint, 60 * 1000)) return;
    void this.request(endpoint).catch(() => {});
  }

  static getToken(): string | null {
    return getTabItem("void_access_token");
  }

  private static getRefreshToken(): string | null {
    return getTabItem("void_refresh_token");
  }

  public static hasSession(): boolean {
    return Boolean(getTabItem("void_access_token") || getTabItem("void_refresh_token"));
  }

  public static setTokens(accessToken: string, refreshToken: string) {
    setTabItem("void_access_token", accessToken);
    setTabItem("void_refresh_token", refreshToken);
    // Clear any stale active workspace from a previous account in this tab
    if (typeof window !== "undefined") {
      sessionStorage.removeItem("void_active_workspace");
    }
  }

  public static clearTokens() {
    removeTabItem("void_access_token");
    removeTabItem("void_refresh_token");
    removeTabItem("void_active_workspace");
    this.invalidateCache();
  }

  public static getActiveWorkspaceId(): string | null {
    return getTabItem("void_active_workspace");
  }

  public static setActiveWorkspaceId(id: string) {
    setTabItem("void_active_workspace", id);
  }

  public static getPostAuthRedirect(): string | null {
    if (typeof window === "undefined") return null;
    return sessionStorage.getItem("void_post_auth_redirect") || localStorage.getItem("void_post_auth_redirect");
  }

  public static setPostAuthRedirect(url: string) {
    setTabItem("void_post_auth_redirect", url);
  }

  public static clearPostAuthRedirect() {
    removeTabItem("void_post_auth_redirect");
  }

  public static async refreshSession(): Promise<boolean> {
    const refreshToken = this.getRefreshToken();
    if (!refreshToken) return false;
    try {
      const resp = await fetch(`${API_BASE_URL}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!resp.ok) return false;
      const body = await resp.json();
      if (body?.success && body?.data?.access_token) {
        setTabItem("void_access_token", body.data.access_token);
        if (body.data.refresh_token) {
          setTabItem("void_refresh_token", body.data.refresh_token);
        }
        return true;
      }
      return false;
    } catch {
      return false;
    }
  }

  public static async request<T>(
    endpoint: string,
    options: RequestInit = {},
    retried = false
  ): Promise<ApiResponse<T>> {
    const method = (options.method || "GET").toUpperCase();
    const isGet = method === "GET" && options.cache !== "no-store" && !retried;
    const dedupKey = isGet ? this.getCacheKey(endpoint) : null;

    if (dedupKey && this.inflightGets.has(dedupKey)) {
      return this.inflightGets.get(dedupKey)! as Promise<ApiResponse<T>>;
    }

    const run = async (): Promise<ApiResponse<T>> => {
      const token = this.getToken();
      const headers: Record<string, string> = {
        "Content-Type": "application/json",
        ...(options.headers as Record<string, string>),
      };

      if (token) {
        headers["Authorization"] = `Bearer ${token}`;
      }

      let response: Response;
      try {
        response = await fetch(`${API_BASE_URL}${endpoint}`, {
          cache: method === "GET" ? "no-store" : options.cache,
          ...options,
          headers,
        });
      } catch (err) {
        return {
          success: false,
          data: null,
          error: {
            code: "NETWORK_ERROR",
            message:
              err instanceof Error && err.message !== "Failed to fetch"
                ? err.message
                : "Cannot connect to API server. Make sure the backend is running.",
          },
        };
      }

      if (
        response.status === 401 &&
        !retried &&
        endpoint !== "/auth/login" &&
        endpoint !== "/auth/refresh" &&
        endpoint !== "/ai/gate/unlock"
      ) {
        const refreshed = await this.refreshSession();
        if (refreshed) {
          return this.request<T>(endpoint, options, true);
        }
      }

      const raw = await response.json();

      if (!response.ok) {
        if (raw && raw.error) {
          return raw as ApiResponse<T>;
        }
        const message =
          typeof raw?.detail === "string"
            ? raw.detail
            : Array.isArray(raw?.detail)
            ? raw.detail[0]?.msg || "Request failed"
            : "Request failed";
        return {
          success: false,
          data: null,
          error: {
            code: `HTTP_${response.status}`,
            message,
            details: raw?.detail,
          },
        };
      }

      const parsed = raw as ApiResponse<T>;
      if (parsed.success) {
        if (method === "GET") {
          if (parsed.data !== null && options.cache !== "no-store") {
            this.setCached(endpoint, parsed.data);
          }
        } else {
          this.inflightGets.clear();
          this.invalidateCache();
        }
      }
      return parsed;
    };

    if (dedupKey) {
      const promise = run().finally(() => {
        this.inflightGets.delete(dedupKey);
      });
      this.inflightGets.set(dedupKey, promise as Promise<ApiResponse<unknown>>);
      return promise;
    }

    return run();
  }
}
