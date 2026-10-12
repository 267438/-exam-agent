/** 执行真实组件的点击处理器；只替换 React 渲染与网络，验证失败重试和预览发布顺序。 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { setImmediate } from "node:timers/promises";
import { runInNewContext } from "node:vm";
import ts from "typescript";
import { examKey } from "../lib/examKey.ts";

function mount(file, props, services) {
  const hooks = [];
  let cursor = 0;
  const react = {
    useState(initial) {
      const index = cursor++;
      if (!(index in hooks)) hooks[index] = initial;
      return [hooks[index], value => { hooks[index] = value; }];
    },
    useRef(initial) {
      const index = cursor++;
      if (!(index in hooks)) hooks[index] = { current: initial };
      return hooks[index];
    },
  };
  const jsx = (type, props) => ({ type, props });
  const testModule = { exports: {} };
  const source = readFileSync(new URL(`../components/exam/${file}.tsx`, import.meta.url), "utf8");
  const { outputText } = ts.transpileModule(source, { compilerOptions: {
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2017,
  } });
  runInNewContext(outputText, {
    module: testModule, exports: testModule.exports,
    require(id) {
      if (id === "react") return react;
      if (id === "react/jsx-runtime") return { jsx, jsxs: jsx };
      if (id === "next/navigation") return { useRouter: () => ({ push() {} }) };
      if (id === "@/services/examService") return services;
      return { default: id };
    },
  });
  function buttons(node, found = []) {
    if (Array.isArray(node)) node.forEach(child => buttons(child, found));
    else if (node?.props) {
      if (node.type === "@/components/ui/Button") found.push(node.props);
      buttons(node.props.children, found);
    }
    return found;
  }
  return {
    button(label) {
      cursor = 0;
      return buttons(testModule.exports.default(props)).find(button => button.children === label);
    },
    async click(label) {
      const button = this.button(label);
      assert.ok(button, `missing button: ${label}`);
      button.onClick();
      await setImmediate();
    },
  };
}

const cryptoDescriptor = Object.getOwnPropertyDescriptor(globalThis, "crypto");
const nativeCrypto = globalThis.crypto;
try {
  // 与局域网 HTTP 相同：没有 randomUUID，仍有安全随机字节。
  Object.defineProperty(globalThis, "crypto", { configurable: true, value: {
    getRandomValues: nativeCrypto.getRandomValues.bind(nativeCrypto),
  } });
  const target = { daily_minutes: 60 };
  const preview = { target, basis: "a".repeat(64), weekly_minutes: [], focus: {}, tasks: [] };
  const props = { catalog: { skills: [{ available: true }] }, progress: {}, onConfirmed: async () => {} };
  const diagnosticKeys = [], confirmKeys = [];
  const enrollment = mount("ExamEnrollment", props, {
    examKey,
    startExamDiagnostic: async key => { diagnosticKeys.push(key); throw Error("network failure"); },
    previewExamPlan: async () => preview,
    confirmExamPlan: async (_target, _basis, key) => { confirmKeys.push(key); throw Error("network failure"); },
  });
  await enrollment.click("开始短诊断");
  await enrollment.click("开始短诊断");
  assert.ok(diagnosticKeys[0].length >= 8);
  assert.equal(diagnosticKeys[0], diagnosticKeys[1]);
  await enrollment.click("跳过诊断，预览入门安排");
  await enrollment.click("确认开始学习");
  await enrollment.click("确认开始学习");
  assert.ok(confirmKeys[0].length >= 8);
  assert.equal(confirmKeys[0], confirmKeys[1]);
  await enrollment.click("返回修改");
  await enrollment.click("跳过诊断，预览入门安排");
  await enrollment.click("确认开始学习");
  assert.notEqual(confirmKeys[0], confirmKeys[2]);

  const brokenKey = () => { throw Error("key generation failed"); };
  const failedEnrollment = mount("ExamEnrollment", props, { examKey: brokenKey, previewExamPlan: async () => preview });
  await failedEnrollment.click("跳过诊断，预览入门安排");
  assert.equal(failedEnrollment.button("确认开始学习"), undefined, "key failure must not publish a confirmable preview");

  const weekProps = {
    plan: { id: 1, revision: 1, target_snapshot: target, week_snapshot: { focus: {} }, change_history: [] },
    progress: { skills: [], tasks: [] }, onChanged: async () => {},
  };
  const adjustmentKeys = [];
  const week = mount("ExamWeekPanel", weekProps, {
    examKey,
    adjustExamPlan: async (_id, body) => {
      if (body.mode === "preview") return { basis: preview.basis, before: 60, after: 40 };
      adjustmentKeys.push(body.idempotency_key);
      throw Error("network failure");
    },
  });
  await week.click("预览变化");
  await week.click("确认这次调整");
  await week.click("确认这次调整");
  assert.ok(adjustmentKeys[0].length >= 8);
  assert.equal(adjustmentKeys[0], adjustmentKeys[1]);
  const failedWeek = mount("ExamWeekPanel", weekProps, { examKey: brokenKey, adjustExamPlan: async () => ({ basis: preview.basis }) });
  await failedWeek.click("预览变化");
  assert.equal(failedWeek.button("确认这次调整"), undefined);
} finally {
  Object.defineProperty(globalThis, "crypto", cryptoDescriptor);
}
console.log("exam interactions: HTTP diagnostic, confirmation, adjustment, retry keys and preview failure passed");
