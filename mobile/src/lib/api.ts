import Constants from "expo-constants";

export const SERVER = String(Constants.expoConfig?.extra?.sunucu ?? "");
const TIMEOUT = 25_000;

/** offline: sunucuya ulaşılamadı · busy: sunucu yanıt veremiyor · refused: istek kabul edilmedi · ended: oturum bitti */
export class ApiError extends Error {
  constructor(readonly kind: "offline" | "busy" | "refused" | "ended", message: string, readonly fields: Record<string, string> = {}) {
    super(message);
  }
}

const OFFLINE = "Bağlantı kurulamadı. İnternetinizi kontrol edip yeniden deneyin.";
const BUSY = "OtelRadar şu an yanıt vermiyor. Birkaç dakika sonra yeniden deneyin.";

let token: string | null = null;
let session = 0; // giriş ve çıkışta artar: önceki oturumun geç gelen yanıtı ayırt edilir
let onEnded: () => void = () => {};
export const setToken = (value: string | null) => { token = value; session += 1; };
export const sessionNow = () => session;
export const whenSessionEnds = (fn: () => void) => { onEnded = fn; };

type Options = { method?: "GET" | "POST" | "DELETE"; body?: unknown; text?: boolean };

export async function request<T>(path: string, { method, body, text }: Options = {}): Promise<T> {
  const used = token;
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), TIMEOUT);
  let status = 0;
  let raw = "";
  try {
    const response = await fetch(`${SERVER}/api/app/v1${path}`, {
      method: method ?? (body === undefined ? "GET" : "POST"),
      headers: {
        Accept: text ? "*/*" : "application/json",
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        ...(used ? { Authorization: `Bearer ${used}` } : {}),
      },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      credentials: "omit",
      signal: abort.signal,
    });
    status = response.status;
    raw = await response.text();
  } catch {
    throw new ApiError("offline", OFFLINE);
  } finally {
    clearTimeout(timer);
  }
  if (status >= 500) throw new ApiError("busy", BUSY);
  if (text && status < 300) return raw as T;
  let json: { detail?: unknown; errors?: Record<string, string> } | null = null;
  try {
    json = raw ? JSON.parse(raw) : null;
  } catch {
    // Otel ya da havaalanı internetinin giriş sayfası gibi yanıtlar veri değildir
    throw new ApiError("offline", "İnternet bağlantınız giriş istiyor olabilir. Tarayıcıda bir sayfa açıp bağlantınızı kontrol edin.");
  }
  if (status === 401) {
    if (used && used === token) onEnded(); // bu arada yeni oturum açıldıysa ona dokunulmaz
    throw new ApiError("ended", typeof json?.detail === "string" ? json.detail : "Oturumunuz sona erdi. Lütfen yeniden giriş yapın.");
  }
  if (status >= 300) throw new ApiError("refused", typeof json?.detail === "string" ? json.detail : "İstek yerine getirilemedi.", json?.errors ?? {});
  return json as T;
}

export const messageOf = (e: unknown) => (e instanceof Error ? e.message : "Beklenmeyen bir sorun oluştu.");
