/**
 * 阅读门禁纯逻辑与持久化兜底的冒烟测试（纯 Node，无测试框架）。
 *
 * 运行：npm run test:reading-gate  或  node scripts/test-reading-gate.mjs
 */

import {
  CHARS_PER_MINUTE,
  MAX_SECONDS,
  MIN_SECONDS,
  countReadableChars,
  customReadingGateKey,
  platformReadingGateKey,
  readingGateStorageKey,
  requiredSecondsForChars,
} from "../lib/readingGate.ts";
import { isGateUnlocked, markGateUnlocked } from "../lib/readingGateStorage.ts";

let failed = 0;

function check(label, actual, expected) {
  const ok = actual === expected;
  console.log(
    `${ok ? "PASS" : "FAIL"} | ${label}${ok ? "" : `\n       实际 = ${JSON.stringify(actual)}\n       期望 = ${JSON.stringify(expected)}`}`,
  );
  if (!ok) failed += 1;
}

/** 造一个内存版 Storage 替身，可选让读 / 写抛异常以模拟隐私模式与配额满 */
function fakeStorage({ throwOnGet = false, throwOnWrite = false } = {}) {
  const map = new Map();
  return {
    getItem(key) {
      if (throwOnGet) throw new Error("getItem blocked");
      return map.has(key) ? map.get(key) : null;
    },
    setItem(key, value) {
      if (throwOnWrite) throw new Error("quota exceeded");
      map.set(key, String(value));
    },
  };
}

/** 注入（或移除）globalThis.localStorage；用 defineProperty 以避免只读属性报错 */
function setGlobalStorage(value) {
  Object.defineProperty(globalThis, "localStorage", {
    value,
    configurable: true,
    writable: true,
  });
}

/** 调用一个函数并报告它是否抛异常 */
function throws(fn) {
  try {
    fn();
    return false;
  } catch {
    return true;
  }
}

// ==================== A. 估时参数（钉死 CHG-047 的新常量）====================
console.log("\n-- A. requiredSecondsForChars --");
check("常量：阅读速度 200 字/分钟", CHARS_PER_MINUTE, 200);
check("常量：时长上限 600 秒", MAX_SECONDS, 600);
check("常量：时长下限 30 秒", MIN_SECONDS, 30);
check("0 字 → 下限", requiredSecondsForChars(0), 30);
check("100 字 → 下限", requiredSecondsForChars(100), 30);
check("700 字 → 210 秒", requiredSecondsForChars(700), 210);
check("1000 字 → 300 秒", requiredSecondsForChars(1000), 300);
check("2000 字 → 上限", requiredSecondsForChars(2000), 600);
check("超长内容 → 上限", requiredSecondsForChars(99999), 600);

// ==================== B. 可读字数剥离 ====================
console.log("\n-- B. countReadableChars --");
check("纯中文", countReadableChars("你好世界"), 4);
check("剥标题号", countReadableChars("# 标题"), 2);
check("剥列表符", countReadableChars("- 项目一\n- 项目二"), 6);
check("剥有序列表符", countReadableChars("1. 第一"), 2);
check("剥强调与行内代码", countReadableChars("这是**重点**和`代码`"), 7);
check("链接留文字丢 URL", countReadableChars("[文档](https://x.com)"), 2);
check("图片留 alt 文字", countReadableChars("![图](u)"), 1);
check("表格只数单元格内容", countReadableChars("| a | b |\n|---|---|\n| 1 | 2 |"), 4);
check("分隔线不计字", countReadableChars("---"), 0);
check("剥 HTML 注释", countReadableChars("前<!-- 注释 -->后"), 2);
check("围栏标记不计、代码正文计入", countReadableChars("```java\nint a = 1;\n```"), 7);
check("围栏内的 # 不当标题", countReadableChars("```\n# not heading\n```"), 11);
check("CRLF 归一", countReadableChars("## a\r\nb"), 2);
check("空串 → 0", countReadableChars(""), 0);
// 故意传非法值，验证守卫（.mjs 无类型检查）
check("undefined → 0", countReadableChars(undefined), 0);

// ==================== C. 持久化 key 命名空间 ====================
console.log("\n-- C. 持久化 key --");
check(
  "基础构造",
  readingGateStorageKey("slug:agent-learning", 3),
  "exam-agent:reading-gate:v1:slug:agent-learning:3",
);
check(
  "平台课 key",
  platformReadingGateKey("agent-learning", 3),
  "exam-agent:reading-gate:v1:slug:agent-learning:3",
);
check("自定义课 key", customReadingGateKey(12, 3), "exam-agent:reading-gate:v1:custom:12:3");
check(
  "同名 slug 与数字 id 不撞 key",
  platformReadingGateKey("1", 2) !== customReadingGateKey(1, 2),
  true,
);
check("不同天不撞 key", platformReadingGateKey("a", 1) !== platformReadingGateKey("a", 2), true);
check("不同课不撞 key", platformReadingGateKey("a", 1) !== platformReadingGateKey("b", 1), true);

// ==================== D. localStorage 兜底 ====================
console.log("\n-- D. localStorage 兜底 --");

setGlobalStorage(fakeStorage());
check("初始未解锁", isGateUnlocked("k"), false);
markGateUnlocked("k");
check("写入后已解锁", isGateUnlocked("k"), true);
check("写入的是非敏感标记", globalThis.localStorage.getItem("k"), "1");

// 无 localStorage（SSR / 被移除）
setGlobalStorage(undefined);
check("无 localStorage 时读取为 false", isGateUnlocked("k"), false);
check("无 localStorage 时写入不抛", throws(() => markGateUnlocked("k")), false);

// 读抛异常（隐私模式）
setGlobalStorage(fakeStorage({ throwOnGet: true }));
check("getItem 抛异常时读取为 false", isGateUnlocked("k"), false);

// 写抛异常（配额满），且不得把「内存里写成功」当成盘上有
setGlobalStorage(fakeStorage({ throwOnWrite: true }));
check("setItem 抛异常时写入不抛", throws(() => markGateUnlocked("k")), false);
check("setItem 抛异常后仍为未解锁", isGateUnlocked("k"), false);

setGlobalStorage(undefined);

if (failed > 0) {
  console.error(`\n${failed} failed`);
  process.exit(1);
}
console.log("\nall passed");
