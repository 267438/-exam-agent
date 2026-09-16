"use client";

/**
 * 新建自定义课程表单：主题 + 可选难度/天数/每日分钟 + 资料（粘贴 / 读文件）。
 *
 * 另有两项**选填**自由文本（均会注入大纲与每天讲义的 prompt）：
 * 「课程描述」= 想从这门课得到什么；「自我身份」= 谁在学、什么基础、每天多少时间。
 *
 * 前端先做长度与条数拦截（后端仍会再校验一次），提交后跳转看板。
 */

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";

import HomeLink from "@/components/HomeLink";
import LogoutButton from "@/components/LogoutButton";

import { createCourse } from "@/services/customCourseService";
import { MaterialInput } from "@/types/customCourse";

const MAX_MATERIALS = 3;
const MAX_MATERIAL_CHARS = 80_000;
const MAX_TOTAL_CHARS = 200_000;
/** 与后端 custom_course_constants 的 DESCRIPTION_MAX_LEN / LEARNER_IDENTITY_MAX_LEN 保持一致 */
const MAX_PERSONAL_TEXT = 500;

const LEVEL_OPTIONS: { value: string; label: string }[] = [
  { value: "", label: "不指定" },
  { value: "beginner", label: "初级" },
  { value: "intermediate", label: "中级" },
  { value: "advanced", label: "高级" },
];

export default function NewCourseForm() {
  const router = useRouter();
  const fileRef = useRef<HTMLInputElement>(null);

  const [topic, setTopic] = useState("");
  const [description, setDescription] = useState("");
  const [learnerIdentity, setLearnerIdentity] = useState("");
  const [level, setLevel] = useState("");
  const [targetDays, setTargetDays] = useState("");
  const [dailyMinutes, setDailyMinutes] = useState("");
  const [materials, setMaterials] = useState<MaterialInput[]>([]);
  const [pasteText, setPasteText] = useState("");
  const [pasteName, setPasteName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const totalChars = materials.reduce((sum, m) => sum + m.text.length, 0);

  const addMaterial = (name: string, text: string): string | null => {
    if (materials.length >= MAX_MATERIALS) return `资料最多 ${MAX_MATERIALS} 份`;
    if (!text.trim()) return "资料内容为空";
    if (text.length > MAX_MATERIAL_CHARS) return `资料「${name}」超过单份上限`;
    if (totalChars + text.length > MAX_TOTAL_CHARS) return "资料合计超过上限";
    setMaterials((prev) => [...prev, { name: name || `粘贴-${prev.length + 1}`, text }]);
    return null;
  };

  const handlePasteAdd = () => {
    const err = addMaterial(pasteName.trim() || `粘贴-${materials.length + 1}`, pasteText);
    if (err) {
      setError(err);
      return;
    }
    setPasteText("");
    setPasteName("");
    setError(null);
  };

  const handleFiles = async (files: FileList | null) => {
    if (!files) return;
    for (const file of Array.from(files)) {
      if (materials.length >= MAX_MATERIALS) {
        setError(`资料最多 ${MAX_MATERIALS} 份`);
        break;
      }
      const text = await file.text();
      const err = addMaterial(file.name, text);
      if (err) {
        setError(err);
        break;
      }
    }
    if (fileRef.current) fileRef.current.value = "";
  };

  const handleSubmit = async () => {
    if (!topic.trim()) {
      setError("请填写学习主题");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const course = await createCourse({
        topic: topic.trim(),
        // 空值发 undefined：http.ts 的 JSON.stringify 会丢弃该 key，后端按「未提供」处理
        description: description.trim() || undefined,
        learner_identity: learnerIdentity.trim() || undefined,
        level: level || undefined,
        target_days: targetDays ? Number(targetDays) : undefined,
        daily_minutes: dailyMinutes ? Number(dailyMinutes) : undefined,
        materials,
      });
      router.push(`/courses/${course.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "创建失败");
      setSubmitting(false);
    }
  };

  return (
    <div className="flex h-screen overflow-hidden bg-gray-50">
      <aside className="w-60 shrink-0 bg-white border-r border-gray-200 flex flex-col p-4 gap-3">
        <h1 className="text-lg font-bold text-gray-800">📚 自定义课程</h1>
        <nav className="flex flex-col gap-1.5">
          <HomeLink />
          <Link
            href="/courses"
            className="px-3 py-1.5 text-sm text-gray-600 rounded-lg hover:bg-gray-100 transition-colors"
          >
            ← 返回列表
          </Link>
        </nav>
        <div className="mt-auto">
          <LogoutButton className="text-xs text-gray-500 hover:text-red-600 transition-colors" />
        </div>
      </aside>

      <main className="flex-1 min-w-0 overflow-y-auto p-6">
        <div className="max-w-2xl mx-auto space-y-5">
          <h2 className="text-lg font-semibold text-gray-800">新建课程</h2>

          {error && (
            <div className="flex items-start justify-between gap-2 text-sm bg-red-50 border border-red-200 text-red-600 rounded-lg px-4 py-3">
              <span>❌ {error}</span>
              <button onClick={() => setError(null)} className="shrink-0">
                ×
              </button>
            </div>
          )}

          <div className="bg-white rounded-xl border border-gray-200 p-5 space-y-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                学习主题 <span className="text-red-500">*</span>
              </label>
              <input
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                maxLength={200}
                placeholder="例如：Java 基础、机器学习入门"
                className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                课程描述
                <span className="ml-1 font-normal text-xs text-gray-400">
                  选填 · 最多 {MAX_PERSONAL_TEXT} 字
                </span>
              </label>
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                maxLength={MAX_PERSONAL_TEXT}
                rows={3}
                placeholder="你希望从这门课得到什么？例如：能独立写 CRUD，不做算法题"
                className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                自我身份
                <span className="ml-1 font-normal text-xs text-gray-400">
                  选填 · 最多 {MAX_PERSONAL_TEXT} 字
                </span>
              </label>
              <textarea
                value={learnerIdentity}
                onChange={(e) => setLearnerIdentity(e.target.value)}
                maxLength={MAX_PERSONAL_TEXT}
                rows={3}
                placeholder="你是谁、什么基础、每天能投入多少？例如：在职考生，每天 1 小时，Java 零基础"
                className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
              <p className="mt-1 text-xs text-gray-400">
                以上两项会用于生成更贴合你情况的大纲与讲义。
              </p>
            </div>

            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">难度</label>
                <select
                  value={level}
                  onChange={(e) => setLevel(e.target.value)}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  {LEVEL_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  期望天数
                </label>
                <input
                  type="number"
                  min={3}
                  max={14}
                  value={targetDays}
                  onChange={(e) => setTargetDays(e.target.value)}
                  placeholder="3–14"
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  每日分钟
                </label>
                <input
                  type="number"
                  min={10}
                  max={480}
                  value={dailyMinutes}
                  onChange={(e) => setDailyMinutes(e.target.value)}
                  placeholder="默认 45"
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            </div>
          </div>

          {/* 资料区 */}
          <div className="bg-white rounded-xl border border-gray-200 p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-medium text-gray-700">
                参考资料（可选，最多 {MAX_MATERIALS} 份）
              </h3>
              <span className="text-xs text-gray-400">
                {materials.length} 份 · {totalChars} 字
              </span>
            </div>

            <div className="flex gap-2">
              <input
                value={pasteName}
                onChange={(e) => setPasteName(e.target.value)}
                placeholder="名称（可选）"
                className="w-40 px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
              <input
                ref={fileRef}
                type="file"
                multiple
                accept=".md,.txt,text/plain,text/markdown"
                onChange={(e) => handleFiles(e.target.files)}
                className="flex-1 text-xs text-gray-600"
              />
            </div>

            <textarea
              value={pasteText}
              onChange={(e) => setPasteText(e.target.value)}
              rows={4}
              placeholder="或直接粘贴资料正文…"
              className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <button
              onClick={handlePasteAdd}
              disabled={!pasteText.trim() || materials.length >= MAX_MATERIALS}
              className="px-4 py-1.5 text-sm border border-blue-200 text-blue-600 rounded-lg hover:bg-blue-50 disabled:opacity-50"
            >
              + 添加这份资料
            </button>

            {materials.length > 0 && (
              <ul className="space-y-1.5">
                {materials.map((m, i) => (
                  <li
                    key={`${m.name}-${i}`}
                    className="flex items-center gap-2 text-xs bg-gray-50 border border-gray-200 rounded-lg px-3 py-1.5"
                  >
                    <span className="truncate text-gray-700">{m.name}</span>
                    <span className="shrink-0 text-gray-400">{m.text.length} 字</span>
                    <button
                      onClick={() =>
                        setMaterials((prev) => prev.filter((_, idx) => idx !== i))
                      }
                      className="ml-auto shrink-0 text-red-500 hover:text-red-700"
                    >
                      移除
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <button
            onClick={handleSubmit}
            disabled={submitting || !topic.trim()}
            className="w-full px-4 py-2.5 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {submitting ? "正在生成大纲…" : "生成大纲"}
          </button>
          <p className="text-xs text-gray-400 text-center">
            生成大纲可能需要 10–40 秒，请勿关闭页面。
          </p>
        </div>
      </main>
    </div>
  );
}
