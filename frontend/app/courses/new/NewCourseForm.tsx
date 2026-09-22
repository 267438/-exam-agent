"use client";

/**
 * 新建自定义课程表单：主题 + 可选难度/天数/每日分钟 + 资料（粘贴 / 读文件）。
 *
 * 另有两项**选填**自由文本（均会注入大纲与每天讲义的 prompt）：
 * 「课程描述」= 想从这门课得到什么；「自我身份」= 谁在学、什么基础、每天多少时间。
 *
 * 前端先做长度与条数拦截（后端仍会再校验一次），提交后跳转看板。
 *
 * 骨架变化（CHG-032）：原左侧全局导航由 AppShell 顶栏承担，本页改为 standard 居中内容页。
 */

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";

import Banner from "@/components/ui/Banner";
import Button, { buttonClasses } from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Input from "@/components/ui/Input";
import PageHeader from "@/components/ui/PageHeader";
import Textarea from "@/components/ui/Textarea";
import { createCourse } from "@/services/customCourseService";
import { MaterialInput } from "@/types/customCourse";
import {
  MAX_MATERIALS,
  validateMaterialBatch,
} from "@/lib/materialValidation";
/** 与后端 custom_course_constants 的 DESCRIPTION_MAX_LEN / LEARNER_IDENTITY_MAX_LEN 保持一致 */
const MAX_PERSONAL_TEXT = 500;
/** 期望天数上限：与后端 custom_course_constants.MAX_TARGET_DAYS / schema 的 le 一致 */
const MAX_TARGET_DAYS = 30;

const LEVEL_OPTIONS: { value: string; label: string }[] = [
  { value: "", label: "不指定" },
  { value: "beginner", label: "初级" },
  { value: "intermediate", label: "中级" },
  { value: "advanced", label: "高级" },
];

/** 原生 select 的统一外观（本期不做 Select 原语） */
const SELECT_CLASS =
  "w-full rounded-md border border-line-strong bg-surface px-3 py-2 text-sm text-ink " +
  "outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20";

/** 表单字段标签的统一外观 */
const LABEL_CLASS = "mb-1 block text-sm font-medium text-secondary";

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
  const [showAdvanced, setShowAdvanced] = useState(false);

  const totalChars = materials.reduce((sum, m) => sum + m.text.length, 0);

  const commitMaterials = (incoming: MaterialInput[]): string | null => {
    const err = validateMaterialBatch(materials, incoming);
    if (err) return err;
    setMaterials((prev) => [...prev, ...incoming]);
    return null;
  };

  const handlePasteAdd = () => {
    const name = pasteName.trim() || `粘贴-${materials.length + 1}`;
    const err = commitMaterials([{ name, text: pasteText }]);
    if (err) {
      setError(err);
      return;
    }
    setPasteText("");
    setPasteName("");
    setError(null);
  };

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const incoming: MaterialInput[] = [];
    for (const file of Array.from(files)) {
      incoming.push({ name: file.name, text: await file.text() });
    }
    const err = commitMaterials(incoming);
    setError(err);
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
    <div className="space-y-5">
      <PageHeader
        title="新建课程"
        description="输入主题与可选资料，生成分天学习大纲。"
        actions={
          <Link href="/courses" className={buttonClasses({ variant: "ghost", size: "sm" })}>
            ← 返回列表
          </Link>
        }
      />

      {error && (
        <Banner tone="danger" onDismiss={() => setError(null)}>
          {error}
        </Banner>
      )}

      <Card title="课程信息" bodyClassName="space-y-4">
        <div>
          <label htmlFor="course-topic" className={LABEL_CLASS}>
            学习主题 <span className="text-danger">*</span>
          </label>
          <Input
            id="course-topic"
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            maxLength={200}
            placeholder="例如：Java 基础、机器学习入门"
          />
        </div>

        <Button
          variant="ghost"
          size="sm"
          type="button"
          onClick={() => setShowAdvanced((open) => !open)}
        >
          {showAdvanced ? "收起更多设置" : "更多设置（描述、身份、天数、资料）"}
        </Button>

        {showAdvanced && (
          <>
        <div>
          <label htmlFor="course-description" className={LABEL_CLASS}>
            课程描述
            <span className="ml-1 text-xs font-normal text-muted">
              选填 · 最多 {MAX_PERSONAL_TEXT} 字
            </span>
          </label>
          <Textarea
            id="course-description"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            maxLength={MAX_PERSONAL_TEXT}
            rows={3}
            placeholder="你希望从这门课得到什么？例如：能独立写 CRUD，不做算法题"
          />
        </div>

        <div>
          <label htmlFor="course-identity" className={LABEL_CLASS}>
            自我身份
            <span className="ml-1 text-xs font-normal text-muted">
              选填 · 最多 {MAX_PERSONAL_TEXT} 字
            </span>
          </label>
          <Textarea
            id="course-identity"
            value={learnerIdentity}
            onChange={(e) => setLearnerIdentity(e.target.value)}
            maxLength={MAX_PERSONAL_TEXT}
            rows={3}
            placeholder="你是谁、什么基础、每天能投入多少？例如：在职考生，每天 1 小时，Java 零基础"
          />
          <p className="mt-1 text-xs text-muted">以上两项会用于生成更贴合你情况的大纲与讲义。</p>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <div>
            <label htmlFor="course-level" className={LABEL_CLASS}>难度</label>
            <select
              id="course-level"
              value={level}
              onChange={(e) => setLevel(e.target.value)}
              className={SELECT_CLASS}
            >
              {LEVEL_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="course-days" className={LABEL_CLASS}>期望天数</label>
            <Input
              id="course-days"
              type="number"
              min={3}
              max={MAX_TARGET_DAYS}
              value={targetDays}
              onChange={(e) => setTargetDays(e.target.value)}
              placeholder="3–30"
            />
          </div>
          <div>
            <label htmlFor="course-minutes" className={LABEL_CLASS}>每日分钟</label>
            <Input
              id="course-minutes"
              type="number"
              min={10}
              max={480}
              value={dailyMinutes}
              onChange={(e) => setDailyMinutes(e.target.value)}
              placeholder="默认 45"
            />
          </div>
        </div>
          </>
        )}
      </Card>

      {showAdvanced && (
      <Card
        title={`参考资料（可选，最多 ${MAX_MATERIALS} 份）`}
        actions={
          <span className="text-xs text-muted">
            {materials.length} 份 · {totalChars} 字
          </span>
        }
        bodyClassName="space-y-3"
      >
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          {/* 名称输入固定宽度：Input 原语自带 w-full，用外层容器限宽才不会与前缀 / flex-1 抢属性 */}
          <div className="w-full sm:w-40 sm:shrink-0">
            <Input
              id="course-material-name"
              value={pasteName}
              onChange={(e) => setPasteName(e.target.value)}
              placeholder="名称（可选）"
            />
          </div>
          <label htmlFor="course-files" className="sr-only">
            上传资料文件
          </label>
          <input
            id="course-files"
            ref={fileRef}
            type="file"
            multiple
            accept=".md,.txt,text/plain,text/markdown"
            onChange={(e) => handleFiles(e.target.files)}
            className="min-w-0 flex-1 text-xs text-secondary"
          />
        </div>

        <Textarea
          value={pasteText}
          onChange={(e) => setPasteText(e.target.value)}
          rows={4}
          placeholder="或直接粘贴资料正文…"
        />

        <Button
          variant="secondary"
          onClick={handlePasteAdd}
          disabled={!pasteText.trim() || materials.length >= MAX_MATERIALS}
        >
          + 添加这份资料
        </Button>

        {materials.length > 0 && (
          <ul className="space-y-1.5">
            {materials.map((m, i) => (
              <li
                key={`${m.name}-${i}`}
                className="flex items-center gap-2 rounded-md border border-line bg-subtle px-3 py-1.5 text-xs"
              >
                <span className="truncate text-ink">{m.name}</span>
                <span className="shrink-0 text-muted">{m.text.length} 字</span>
                <Button
                  variant="danger-ghost"
                  size="sm"
                  className="ml-auto shrink-0"
                  onClick={() => setMaterials((prev) => prev.filter((_, idx) => idx !== i))}
                >
                  移除
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Card>
      )}

      <Button
        className="w-full"
        loading={submitting}
        disabled={!topic.trim()}
        onClick={handleSubmit}
      >
        {submitting ? "正在提交…" : "生成大纲"}
      </Button>
      <p className="text-center text-xs text-muted">
        提交后即可进入课程页，大纲在后台生成，无需在本页等待。
      </p>
    </div>
  );
}
