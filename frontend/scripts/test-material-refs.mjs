/**
 * formatMaterialRef 冒烟测试（纯 Node，无测试框架）。
 *
 * 运行：npm run test:material-refs  或  node scripts/test-material-refs.mjs
 */

import { formatMaterialRef } from "../lib/materialRefs.ts";

let failed = 0;

function check(label, actual, expected) {
  const ok = actual === expected;
  console.log(
    `${ok ? "PASS" : "FAIL"} | ${label}${ok ? "" : `\n       实际 = ${JSON.stringify(actual)}\n       期望 = ${JSON.stringify(expected)}`}`,
  );
  if (!ok) failed += 1;
}

check("合法锚点", formatMaterialRef("material:12:3"), "资料 12 · 第 3 块");
check("资料 1 第 1 块", formatMaterialRef("material:1:1"), "资料 1 · 第 1 块");
check("空字符串原样返回", formatMaterialRef(""), "");
check("未知前缀原样返回", formatMaterialRef("chunk:12:3"), "chunk:12:3");
check("缺段原样返回", formatMaterialRef("material:12"), "material:12");
check("非数字段原样返回", formatMaterialRef("material:ab:3"), "material:ab:3");
check("多余段原样返回", formatMaterialRef("material:12:3:4"), "material:12:3:4");
check("纯文本原样返回", formatMaterialRef("资料原文"), "资料原文");

if (failed > 0) {
  console.error(`\n${failed} failed`);
  process.exit(1);
}
console.log("\nall passed");
