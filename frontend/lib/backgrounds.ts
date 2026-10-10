/**
 * 页面背景预设（CHG-052）。
 *
 * 每张图只携带 5 个值：地址、卷首裁切、纸面色、深一档纸色、标题洗白。
 * 组件不直接写图片地址。选择存在本机：预设名进 localStorage，
 * 自选图片进 IndexedDB（localStorage 装不下）。
 *
 * 首屏脚本 `backgroundBootScript()` 与这里的预设表必须是同一份数据，
 * 否则刷新时会先闪默认图再跳到用户选的图。
 */

export const BG_STORAGE_KEY = "la-bg";
export const BG_META_KEY = "la-bg-meta";

const IDB_NAME = "la-background";
const IDB_STORE = "images";
const IDB_KEY = "custom";

/** 自选图片上限。更大的文件会拖慢 IndexedDB，也没有卷首需要的清晰度。 */
export const BG_MAX_BYTES = 8 * 1024 * 1024;

export type BgKey = "mist" | "ink" | "grid" | "books" | "plain" | "custom";

export type BgPreset = {
  name: string;
  url: string;
  pos: string;
  paper: string;
  deep: string;
  wash: string;
};

export const BG_PRESETS: Record<Exclude<BgKey, "custom">, BgPreset> = {
  mist: {
    name: "雾青山水",
    url: "/app-bg-mist.webp",
    pos: "50% 55%",
    paper: "#F5F4EC",
    deep: "#E5E9DF",
    wash: "rgba(245, 244, 236, 0.94)",
  },
  ink: {
    name: "水墨山水",
    url: "/app-bg-v4.jpg",
    pos: "50% 32%",
    paper: "#EEEAE2",
    deep: "#E2DCD0",
    wash: "rgba(240, 236, 228, 0.92)",
  },
  grid: {
    name: "晨光书房",
    url: "/app-bg-library.png",
    pos: "50% 35%",
    paper: "#F2EADD",
    deep: "#E5D7C3",
    wash: "rgba(248, 239, 224, 0.92)",
  },
  books: {
    name: "纸艺叠影",
    url: "/app-bg-paper-art.png",
    pos: "50% 35%",
    paper: "#F0F0E8",
    deep: "#E0E4D8",
    wash: "rgba(243, 244, 235, 0.92)",
  },
  plain: {
    name: "纯纸面",
    url: "",
    pos: "50% 50%",
    paper: "#F1EFEA",
    deep: "#E6E2DA",
    wash: "transparent",
  },
};

export type BgPaint = Pick<BgPreset, "url" | "pos" | "paper" | "deep" | "wash">;

let blobUrl: string | null = null;

function cssUrl(url: string): string {
  return url ? `url("${url}")` : "none";
}

/** 把 5 个值写到根节点。`url` 可以是站内路径或 blob:。 */
export function paintBackground(key: string, paint: BgPaint): void {
  if (typeof document === "undefined") return;
  if (blobUrl && blobUrl !== paint.url) {
    URL.revokeObjectURL(blobUrl);
    blobUrl = null;
  }
  if (paint.url.startsWith("blob:")) blobUrl = paint.url;
  const root = document.documentElement;
  root.style.setProperty("--bg-url", cssUrl(paint.url));
  root.style.setProperty("--bg-pos", paint.pos);
  root.style.setProperty("--paper", paint.paper);
  root.style.setProperty("--paper-deep", paint.deep);
  root.style.setProperty("--wash", paint.wash);
  root.dataset.bg = key;
  window.dispatchEvent(new Event("la-bg"));
}

export function subscribeBackground(onChange: () => void): () => void {
  window.addEventListener("la-bg", onChange);
  return () => window.removeEventListener("la-bg", onChange);
}

export function backgroundKey(): BgKey {
  const key = document.documentElement.dataset.bg;
  if (key === "mist" || key === "grid" || key === "books" || key === "plain" || key === "custom" || key === "ink") {
    return key;
  }
  return "mist";
}

export function applyPreset(key: Exclude<BgKey, "custom">): void {
  const preset = BG_PRESETS[key];
  paintBackground(key, preset);
  try {
    localStorage.setItem(BG_STORAGE_KEY, key);
    localStorage.removeItem(BG_META_KEY);
  } catch {
    // 无存储时本次会话仍然换图
  }
}

/** 与白色混合，用来从图片平均色推出纸面色。t 越大越接近白。 */
export function mixWithWhite(rgb: [number, number, number], t: number): string {
  const m = (c: number) => Math.round(c + (255 - c) * t);
  return `rgb(${m(rgb[0])}, ${m(rgb[1])}, ${m(rgb[2])})`;
}

export function washFromRgb(rgb: [number, number, number]): string {
  const m = (c: number) => Math.round(c + (255 - c) * 0.88);
  return `rgba(${m(rgb[0])}, ${m(rgb[1])}, ${m(rgb[2])}, 0.92)`;
}

/** 取图片平均色，配出纸面色。失败时抛出给选择器展示。 */
export async function paintFromFile(file: File): Promise<BgPaint> {
  if (!file.type.startsWith("image/")) {
    throw new Error("请选择图片文件");
  }
  if (file.size > BG_MAX_BYTES) {
    throw new Error("图片请小于 8MB");
  }
  const bitmap = await createImageBitmap(file);
  const canvas = document.createElement("canvas");
  canvas.width = 24;
  canvas.height = 24;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) {
    bitmap.close();
    throw new Error("无法读取这张图片");
  }
  ctx.drawImage(bitmap, 0, 0, 24, 24);
  bitmap.close();
  const data = ctx.getImageData(0, 0, 24, 24).data;
  let r = 0;
  let g = 0;
  let b = 0;
  const n = data.length / 4;
  for (let i = 0; i < data.length; i += 4) {
    r += data[i];
    g += data[i + 1];
    b += data[i + 2];
  }
  const avg: [number, number, number] = [r / n, g / n, b / n];
  return {
    url: URL.createObjectURL(file),
    pos: "50% 40%",
    paper: mixWithWhite(avg, 0.84),
    deep: mixWithWhite(avg, 0.72),
    wash: washFromRgb(avg),
  };
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(IDB_NAME, 1);
    req.onupgradeneeded = () => {
      if (!req.result.objectStoreNames.contains(IDB_STORE)) {
        req.result.createObjectStore(IDB_STORE);
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error ?? new Error("打不开本地图片库"));
  });
}

async function idbPut(blob: Blob): Promise<void> {
  const db = await openDb();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(IDB_STORE, "readwrite");
    tx.objectStore(IDB_STORE).put(blob, IDB_KEY);
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error ?? new Error("图片没有保存下来"));
  });
  db.close();
}

async function idbGet(): Promise<Blob | null> {
  const db = await openDb();
  const blob = await new Promise<Blob | null>((resolve, reject) => {
    const tx = db.transaction(IDB_STORE, "readonly");
    const req = tx.objectStore(IDB_STORE).get(IDB_KEY);
    req.onsuccess = () => {
      const value = req.result;
      resolve(value instanceof Blob ? value : null);
    };
    req.onerror = () => reject(req.error ?? new Error("读不到已保存的图片"));
  });
  db.close();
  return blob;
}

/**
 * 把自选图画上，并尽量存进本机。
 * 返回 session 表示这次能看，刷新后会回到雾青山水。
 */
export async function applyCustomFile(file: File): Promise<"saved" | "session"> {
  const paint = await paintFromFile(file);
  paintBackground("custom", paint);
  const meta = JSON.stringify({
    pos: paint.pos,
    paper: paint.paper,
    deep: paint.deep,
    wash: paint.wash,
  });
  try {
    await idbPut(file);
    localStorage.setItem(BG_STORAGE_KEY, "custom");
    localStorage.setItem(BG_META_KEY, meta);
    return "saved";
  } catch {
    return "session";
  }
}

/** 刷新后把 IndexedDB 里的图补回 --bg-url。首屏脚本只能先铺纸色。 */
export async function hydrateCustomBackground(): Promise<void> {
  if (typeof document === "undefined") return;
  if (document.documentElement.dataset.bg !== "custom") return;
  let meta: BgPaint | null = null;
  try {
    const raw = localStorage.getItem(BG_META_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<BgPaint>;
      if (parsed.paper && parsed.deep && parsed.wash && parsed.pos) {
        meta = { url: "", pos: parsed.pos, paper: parsed.paper, deep: parsed.deep, wash: parsed.wash };
      }
    }
  } catch {
    meta = null;
  }
  try {
    const blob = await idbGet();
    if (!blob || !meta) {
      applyPreset("mist");
      return;
    }
    paintBackground("custom", { ...meta, url: URL.createObjectURL(blob) });
  } catch {
    applyPreset("mist");
  }
}

/** 在 React 绘制前执行，避免刷新时先闪默认水墨再换成用户选的图。 */
export function backgroundBootScript(): string {
  const presets = JSON.stringify(
    Object.fromEntries(
      Object.entries(BG_PRESETS).map(([key, preset]) => [
        key,
        {
          url: preset.url,
          pos: preset.pos,
          paper: preset.paper,
          deep: preset.deep,
          wash: preset.wash,
        },
      ]),
    ),
  );
  return `(function(){var presets=${presets};var key="mist";try{key=localStorage.getItem(${JSON.stringify(BG_STORAGE_KEY)})||"mist";}catch(e){}var picked=presets[key];if(key==="custom"){try{picked=JSON.parse(localStorage.getItem(${JSON.stringify(BG_META_KEY)})||"");}catch(e){picked=null;}if(picked)picked.url="";}if(!picked||!picked.paper){picked=presets.mist;key="mist";}var root=document.documentElement;root.style.setProperty("--bg-url",picked.url?'url("'+picked.url+'")':"none");root.style.setProperty("--bg-pos",picked.pos||"50% 40%");root.style.setProperty("--paper",picked.paper);root.style.setProperty("--paper-deep",picked.deep);root.style.setProperty("--wash",picked.wash);root.dataset.bg=key;})();`;
}
