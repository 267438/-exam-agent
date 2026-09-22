/**
 * 资料批量校验冒烟测试（纯 Node，无测试框架）。
 *
 * 运行：npm run test:material-validation  或  node scripts/test-material-validation.mjs
 */

import {
  MAX_MATERIAL_CHARS,
  MAX_TOTAL_CHARS,
  validateMaterialBatch,
} from "../lib/materialValidation.ts";

let failed = 0;

function check(label, actual, expected) {
  const ok = actual === expected;
  console.log(
    `${ok ? "PASS" : "FAIL"} | ${label}${ok ? "" : `\n       实际 = ${JSON.stringify(actual)}\n       期望 = ${JSON.stringify(expected)}`}`,
  );
  if (!ok) failed += 1;
}

function file(name, chars) {
  return { name, text: "字".repeat(chars) };
}

check(
  "一次选择 4 份立即拒绝",
  validateMaterialBatch([], [file("a.txt", 10), file("b.txt", 10), file("c.txt", 10), file("d.txt", 10)]),
  "资料最多 3 份",
);

check(
  "已有 2 份再选 2 份立即拒绝",
  validateMaterialBatch([file("old1.md", 10), file("old2.md", 10)], [file("n1.md", 10), file("n2.md", 10)]),
  "资料最多 3 份",
);

check(
  "批次合计超限",
  validateMaterialBatch(
    [file("old.md", 120_000)],
    [file("n1.md", 50_000), file("n2.md", 40_000)],
  ),
  `资料合计超过上限（${MAX_TOTAL_CHARS} 字）`,
);

check(
  "合法批次通过",
  validateMaterialBatch(
    [file("old.md", 100)],
    [file("n1.md", 100), file("n2.md", 100)],
  ),
  null,
);

check(
  "空文件拒绝",
  validateMaterialBatch([], [{ name: "empty.txt", text: "   " }]),
  "资料「empty.txt」内容为空",
);

check(
  "单份超限拒绝且不看其它文件是否合法",
  validateMaterialBatch([], [file("big.txt", MAX_MATERIAL_CHARS + 1), file("ok.txt", 10)]),
  `资料「big.txt」超过单份上限（${MAX_MATERIAL_CHARS} 字）`,
);

check("空批次通过", validateMaterialBatch([], []), null);

if (failed > 0) {
  console.error(`\n${failed} failed`);
  process.exit(1);
}
console.log("\nall passed");
