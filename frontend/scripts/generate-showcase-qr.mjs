/**
 * 离线生成 /showcase 的二维码（docs/specs/2026-09-23-showcase-design.md §9）。
 *
 * 纯 Node、零依赖：QR 字节模式 + Reed-Solomon 纠错 + 掩码 0，自动选最小可用版本，
 * 输出 SVG 到 public/showcase-qr.svg（矢量可直接用于大屏；组件引用的是 .svg）。
 *
 * 部署到真实域名后重跑：
 *   SHOWCASE_QR_URL=https://<域名>/register node scripts/generate-showcase-qr.mjs
 * 并同步修改 components/showcase/ShowcaseScreen.tsx 的 QR_URL。
 */

import { writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));

/** 二维码内容。换域名时改这里（或用环境变量覆盖）。 */
const QR_TARGET = process.env.SHOWCASE_QR_URL || "http://localhost:3000/register";

/* ---------------- QR 编码（字节模式，纠错级 L，掩码 0） ---------------- */

/** 版本 1..10、纠错级 L：每版本 [总码字, 纠错码字]，数据码字 = 总 - 纠错 */
const VERSION_EC_L = [
  null,
  [26, 7],
  [44, 10],
  [70, 15],
  [100, 20],
  [134, 26],
  [172, 36],
  [196, 40],
  [242, 48],
  [292, 60],
  [346, 72],
];

/** 版本 2..7 的对齐图案中心坐标（v1 无对齐图案） */
const ALIGN_CENTERS = {
  2: [6, 18],
  3: [6, 22],
  4: [6, 26],
  5: [6, 30],
  6: [6, 34],
  7: [6, 22, 38],
};

/* 伽罗瓦域 GF(256) */
const EXP = new Array(512);
const LOG = new Array(256);
(() => {
  let x = 1;
  for (let i = 0; i < 255; i++) {
    EXP[i] = x;
    LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) EXP[i] = EXP[i - 255];
})();

function gfMul(a, b) {
  return a === 0 || b === 0 ? 0 : EXP[LOG[a] + LOG[b]];
}

function rsGenerator(degree) {
  let poly = [1];
  for (let i = 0; i < degree; i++) {
    const next = new Array(poly.length + 1).fill(0);
    for (let j = 0; j < poly.length; j++) {
      next[j] ^= gfMul(poly[j], EXP[i]);
      next[j + 1] ^= poly[j];
    }
    poly = next;
  }
  return poly;
}

function rsEncode(data, degree) {
  const gen = rsGenerator(degree);
  const res = new Array(degree).fill(0);
  for (const byte of data) {
    const factor = byte ^ res.shift();
    res.push(0);
    if (factor !== 0) {
      for (let i = 0; i < degree; i++) res[i] ^= gfMul(gen[i + 1] ?? 0, factor);
    }
  }
  return res;
}

/** 版本 ≤ 9：字节模式的长度字段是 8 位 */
function pickVersion(byteLen) {
  for (let v = 1; v <= 10; v++) {
    const [total, ec] = VERSION_EC_L[v];
    const dataCapacity = total - ec;
    // 4 位模式 + 8 位长度 + 数据 + 终止符
    if (byteLen * 8 + 12 + 4 <= dataCapacity * 8) return v;
  }
  throw new Error(`内容过长：${byteLen} 字节超出版本 10-L 容量`);
}

function encodeQr(text) {
  const bytes = new TextEncoder().encode(text);
  const version = pickVersion(bytes.length);
  const [totalCodewords, ecCount] = VERSION_EC_L[version];
  const dataCount = totalCodewords - ecCount;

  // 位流：模式(0100) + 长度(8bit) + 数据 + 终止符 + 对齐 + 填充
  const bits = [];
  const push = (val, len) => {
    for (let i = len - 1; i >= 0; i--) bits.push((val >> i) & 1);
  };
  push(0b0100, 4);
  push(bytes.length, 8);
  for (const b of bytes) push(b, 8);
  const capacity = dataCount * 8;
  push(0, Math.min(4, capacity - bits.length));
  while (bits.length % 8 !== 0) bits.push(0);
  const data = [];
  for (let i = 0; i < bits.length; i += 8) {
    data.push(parseInt(bits.slice(i, i + 8).join(""), 2));
  }
  const pad = [0xec, 0x11];
  for (let i = 0; data.length < dataCount; i++) data.push(pad[i % 2]);

  const all = [...data, ...rsEncode(data, ecCount)];

  const size = 17 + version * 4;
  const m = Array.from({ length: size }, () => new Array(size).fill(null));
  const reserved = Array.from({ length: size }, () => new Array(size).fill(false));

  const finder = (r, c) => {
    for (let dr = -1; dr <= 7; dr++) {
      for (let dc = -1; dc <= 7; dc++) {
        const rr = r + dr;
        const cc = c + dc;
        if (rr < 0 || rr >= size || cc < 0 || cc >= size) continue;
        reserved[rr][cc] = true;
        const inOuter = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
        const edge = dr === 0 || dr === 6 || dc === 0 || dc === 6;
        const core = dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4;
        m[rr][cc] = inOuter && (edge || core) ? 1 : 0;
      }
    }
  };
  finder(0, 0);
  finder(0, size - 7);
  finder(size - 7, 0);

  // 对齐图案（跳过与定位图案重叠的角）
  const centers = ALIGN_CENTERS[version] ?? [];
  for (const r of centers) {
    for (const c of centers) {
      if (reserved[r]?.[c]) continue;
      for (let dr = -2; dr <= 2; dr++) {
        for (let dc = -2; dc <= 2; dc++) {
          const rr = r + dr;
          const cc = c + dc;
          reserved[rr][cc] = true;
          m[rr][cc] = Math.max(Math.abs(dr), Math.abs(dc)) !== 1 ? 1 : 0;
        }
      }
    }
  }

  // 时序图案
  for (let i = 8; i < size - 8; i++) {
    if (!reserved[6][i]) {
      m[6][i] = i % 2 === 0 ? 1 : 0;
      reserved[6][i] = true;
    }
    if (!reserved[i][6]) {
      m[i][6] = i % 2 === 0 ? 1 : 0;
      reserved[i][6] = true;
    }
  }

  // 格式信息（L 级 + 掩码 0）
  const FORMAT = 0b111011111000100;
  const fmtA = [];
  for (let i = 0; i <= 5; i++) fmtA.push([8, i]);
  fmtA.push([8, 7], [8, 8], [7, 8]);
  for (let i = 5; i >= 0; i--) fmtA.push([i, 8]);
  const fmtB = [];
  for (let i = 0; i <= 7; i++) fmtB.push([size - 1 - i, 8]);
  for (let i = 0; i <= 6; i++) fmtB.push([8, size - 7 + i]);
  fmtA.forEach(([r, c], i) => {
    m[r][c] = (FORMAT >> (14 - i)) & 1;
    reserved[r][c] = true;
  });
  fmtB.forEach(([r, c], i) => {
    m[r][c] = (FORMAT >> (14 - i)) & 1;
    reserved[r][c] = true;
  });
  m[size - 8][8] = 1; // 固定暗模块
  reserved[size - 8][8] = true;

  // 数据：之字形 + 掩码 0（(r+c)%2==0 翻转）
  let bitIdx = 0;
  const totalBits = all.flatMap((b) => {
    const arr = [];
    for (let i = 7; i >= 0; i--) arr.push((b >> i) & 1);
    return arr;
  });
  let upward = true;
  for (let col = size - 1; col > 0; col -= 2) {
    if (col === 6) col = 5;
    for (let i = 0; i < size; i++) {
      const row = upward ? size - 1 - i : i;
      for (const cc of [col, col - 1]) {
        if (reserved[row][cc]) continue;
        let bit = totalBits[bitIdx++] ?? 0;
        if ((row + cc) % 2 === 0) bit ^= 1;
        m[row][cc] = bit;
      }
    }
    upward = !upward;
  }
  return m.map((row) => row.map((v) => v ?? 0));
}

const matrix = encodeQr(QR_TARGET);
const size = matrix.length;
const quiet = 4;
const total = size + quiet * 2;
const rects = [];
matrix.forEach((row, r) => {
  row.forEach((v, c) => {
    if (v) rects.push(`<rect x="${c + quiet}" y="${r + quiet}" width="1" height="1"/>`);
  });
});
const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${total} ${total}" shape-rendering="crispEdges">
<rect width="${total}" height="${total}" fill="#ffffff"/>
<g fill="#1c2736">${rects.join("")}</g>
</svg>
`;

const out = join(HERE, "..", "public", "showcase-qr.svg");
writeFileSync(out, svg);
console.log(`已生成 ${out}（${size}×${size} 模块）`);
console.log(`内容：${QR_TARGET}`);
console.log("部署到真实域名后：SHOWCASE_QR_URL=https://<域名>/register node scripts/generate-showcase-qr.mjs");

