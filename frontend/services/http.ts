/**
 * 同源 HTTP 封装 —— CHG-010
 *
 * 所有业务请求一律走同源的 BFF 代理 `/api/proxy/*`：
 * - Cookie 自动携带（httpOnly，JS 读不到），无需手动加 Authorization
 * - 同源，不经过 CORS
 * - 未登录时后端/代理返回 **401**，这里统一抛 `UnauthorizedError`，
 *   便于调用方决定「跳登录页」还是「提示」。
 *
 * ★ 约定：页面与组件**不要直接 fetch**，一律经 services/* 调用本模块，
 *   否则很容易漏掉同源前缀或错误处理（方案 R9）。
 */

/** 未登录（401）专用错误类型，便于上层区分处理。 */
export class UnauthorizedError extends Error {
  constructor(message = "登录已失效，请重新登录") {
    super(message);
    this.name = "UnauthorizedError";
  }
}

/**
 * 业务错误：携带 HTTP 状态码与可选的业务 code。
 *
 * 后端自定义课程接口在状态冲突时会返回
 * `{ detail: { code: "generating", message: "..." } }`，
 * 前端据此区分「正在生成」以触发轮询。
 */
export class ApiError extends Error {
  status: number;
  code?: string;
  extra: Record<string, string>;

  constructor(message: string, status: number, code?: string, extra: Record<string, string> = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.extra = extra;
  }
}

/** 同源代理基地址。 */
export const PROXY_BASE = "/api/proxy";

/** 把 FastAPI 的错误体解析成带中文信息的 Error。 */
async function toError(response: Response, fallback: string): Promise<Error> {
  const body = await response.json().catch(() => ({ detail: fallback }));

  let message: string = fallback;
  let code: string | undefined;
  const extra: Record<string, string> = {};
  const detail = body?.detail;
  if (typeof detail === "string") {
    message = detail;
  } else if (Array.isArray(detail)) {
    // FastAPI 的 422 校验错误 detail 是数组
    message = detail.map((d: { msg?: string }) => d?.msg ?? "").join("；") || fallback;
  } else if (detail && typeof detail === "object") {
    // 业务错误体：{ code, message }
    if (typeof detail.message === "string") message = detail.message;
    if (typeof detail.code === "string") code = detail.code;
    for (const key of ["href", "active_run_id", "label", "course_title"] as const) {
      if (typeof detail[key] === "string") extra[key] = detail[key];
    }
  }

  if (response.status === 401) {
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
      const next = window.location.pathname + window.location.search;
      window.location.href = `/login?next=${encodeURIComponent(next || "/")}`;
    }
    return new UnauthorizedError(message || "登录已失效，请重新登录");
  }
  return new ApiError(message || `${fallback}: HTTP ${response.status}`, response.status, code, extra);
}

/** 构造同源代理 URL（自动拼接查询参数）。 */
export function proxyUrl(
  path: string,
  params?: Record<string, string | number | undefined | null>,
): string {
  const url = `${PROXY_BASE}/${path.replace(/^\/+/, "")}`;
  if (!params) return url;
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const query = search.toString();
  return query ? `${url}?${query}` : url;
}

/** 发起同源请求并解析 JSON。 */
export async function requestJson<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    params?: Record<string, string | number | undefined | null>;
    fallbackMessage?: string;
    /** 覆盖默认超时（毫秒）；不传则不设超时（SSE 等长连接不适用）。 */
    timeoutMs?: number;
  } = {},
): Promise<T> {
  const { method = "GET", body, params, fallbackMessage = "请求失败", timeoutMs } = options;

  const response = await fetch(proxyUrl(path, params), {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
    signal: timeoutMs ? AbortSignal.timeout(timeoutMs) : undefined,
  });

  if (!response.ok) {
    throw await toError(response, fallbackMessage);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return response.json() as Promise<T>;
}

/**
 * 发起同源 SSE 流式请求。
 *
 * 返回 `Response` 交给调用方自行读取流（各模块的 SSE 解析细节不同）。
 */
export async function requestStream(
  path: string,
  body: unknown,
  fallbackMessage = "请求失败",
): Promise<Response> {
  const response = await fetch(proxyUrl(path), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw await toError(response, fallbackMessage);
  }
  return response;
}
