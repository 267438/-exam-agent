"use client";

/**
 * 错题详情（CHG-032）：查看 / 编辑单条错题，可切换掌握度或删除。
 *
 * 骨架变化同列表页：去掉自带左侧导航，交给 AppShell 顶栏；
 * 顶栏原「编辑 / 删除」按钮区已合并进 PageHeader 的 actions。
 */

import { useState, useEffect } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Button, { buttonClasses } from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Input from "@/components/ui/Input";
import PageHeader from "@/components/ui/PageHeader";
import Spinner from "@/components/ui/Spinner";
import Textarea from "@/components/ui/Textarea";
import { WrongQuestion, WrongQuestionUpdate } from "@/types/review";
import {
  getWrongQuestion,
  updateWrongQuestion,
  deleteWrongQuestion,
} from "@/services/reviewService";

const MASTERY_LABELS: Record<number, string> = {
  0: "未掌握",
  1: "已复习",
  2: "已掌握",
};
const MASTERY_TONES: Record<number, "red" | "amber" | "green"> = {
  0: "red",
  1: "amber",
  2: "green",
};

/** 原生 select 的统一外观（与列表页同款，本期不做 Select 原语） */
const SELECT_CLASS =
  "w-full rounded-md border border-line-strong bg-surface px-3 py-2 text-sm text-ink " +
  "outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20";

export default function ReviewDetailPage() {
  const params = useParams();
  const router = useRouter();
  const id = Number(params.id);

  const [item, setItem] = useState<WrongQuestion | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [editData, setEditData] = useState<WrongQuestionUpdate>({});

  useEffect(() => {
    (async () => {
      try {
        const data = await getWrongQuestion(id);
        setItem(data);
        setEditData({
          question: data.question,
          user_answer: data.user_answer,
          correct_answer: data.correct_answer,
          module: data.module,
          error_reason: data.error_reason,
          analysis: data.analysis,
          avoidance_tip: data.avoidance_tip,
          mastery_level: data.mastery_level,
        });
      } catch (err) {
        setError(err instanceof Error ? err.message : "加载失败");
      } finally {
        setLoading(false);
      }
    })();
  }, [id]);

  const handleSave = async () => {
    if (!item) return;
    try {
      const updated = await updateWrongQuestion(item.id, editData);
      setItem(updated);
      setEditing(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存失败");
    }
  };

  const handleDelete = async () => {
    if (!item || !confirm("确定删除这条错题记录吗？")) return;
    try {
      await deleteWrongQuestion(item.id);
      router.push("/review");
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除失败");
    }
  };

  const handleMasteryChange = async (level: 0 | 1 | 2) => {
    if (!item) return;
    try {
      const updated = await updateWrongQuestion(item.id, { mastery_level: level });
      setItem(updated);
      setEditData((prev) => ({ ...prev, mastery_level: level }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "更新失败");
    }
  };

  /** 放弃编辑：把表单恢复成当前记录 */
  const handleCancelEdit = () => {
    if (!item) return;
    setEditing(false);
    setEditData({
      question: item.question,
      user_answer: item.user_answer,
      correct_answer: item.correct_answer,
      module: item.module,
      error_reason: item.error_reason,
      analysis: item.analysis,
      avoidance_tip: item.avoidance_tip,
      mastery_level: item.mastery_level,
    });
  };

  if (loading) {
    return (
      <div className="flex h-60 items-center justify-center gap-2 text-sm text-muted">
        <Spinner size="md" />
        加载中…
      </div>
    );
  }

  if (error && !item) {
    return (
      <div className="flex h-60 flex-col items-center justify-center gap-4">
        <Banner tone="danger">{error}</Banner>
        <Link href="/review" className={buttonClasses({ variant: "secondary", size: "sm" })}>
          返回错题本
        </Link>
      </div>
    );
  }

  if (!item) return null;

  return (
    <div className="space-y-5">
      {item.module === "考公专项" && <Banner>这里的掌握标记是人工自评，专项验证仍以作答证据为准。<Link className="ml-2 underline" href="/exam">查看专项证据与到期任务</Link></Banner>}
      <PageHeader
        title="错题详情"
        description={`${item.module} · 创建于 ${new Date(item.created_at).toLocaleDateString("zh-CN")}`}
        actions={
          <>
            <Link href="/review" className={buttonClasses({ variant: "ghost", size: "sm" })}>
              ← 返回列表
            </Link>

            {/* 掌握状态：点击直接切换（不走编辑模式） */}
            <div className="flex gap-1" role="group" aria-label="掌握状态">
              {([0, 1, 2] as const).map((level) => (
                <button
                  key={level}
                  type="button"
                  aria-pressed={item.mastery_level === level}
                  onClick={() => handleMasteryChange(level)}
                  className="shrink-0"
                >
                  <Badge
                    tone={item.mastery_level === level ? MASTERY_TONES[level] : "neutral"}
                    className={item.mastery_level === level ? "" : "opacity-60"}
                  >
                    {item.module === "考公专项" ? "人工自评：" : ""}{MASTERY_LABELS[level]}
                  </Badge>
                </button>
              ))}
            </div>

            {editing ? (
              <>
                <Button size="sm" onClick={handleSave}>
                  保存修改
                </Button>
                <Button variant="secondary" size="sm" onClick={handleCancelEdit}>
                  取消
                </Button>
              </>
            ) : (
              <Button variant="secondary" size="sm" onClick={() => setEditing(true)}>
                编辑
              </Button>
            )}

            <Button
              variant="danger-ghost"
              size="sm"
              onClick={handleDelete}
            >
              删除
            </Button>
          </>
        }
      />

      {error && (
        <Banner tone="danger" onDismiss={() => setError(null)}>
          {error}
        </Banner>
      )}

      <Card bodyClassName="space-y-6">
        {/* 题目 */}
        <div>
          <label htmlFor="review-question" className="mb-2 block text-sm font-medium text-secondary">题目内容</label>
          {editing ? (
            <Textarea
              id="review-question"
              value={editData.question || ""}
              onChange={(e) => setEditData({ ...editData, question: e.target.value })}
              rows={4}
            />
          ) : (
            <p className="text-[15px] leading-7 whitespace-pre-wrap text-ink">{item.question}</p>
          )}
        </div>

        <hr className="border-line" />

        {/* 答案对比 */}
        <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
          <div>
            <label htmlFor="review-user-answer" className="mb-2 block text-sm font-medium text-secondary">我的答案</label>
            {editing ? (
              <Input
                id="review-user-answer"
                value={editData.user_answer || ""}
                onChange={(e) => setEditData({ ...editData, user_answer: e.target.value })}
              />
            ) : (
              <p className="font-medium text-danger">{item.user_answer || "—"}</p>
            )}
          </div>
          <div>
            <label htmlFor="review-correct-answer" className="mb-2 block text-sm font-medium text-secondary">正确答案</label>
            {editing ? (
              <Input
                id="review-correct-answer"
                value={editData.correct_answer || ""}
                onChange={(e) => setEditData({ ...editData, correct_answer: e.target.value })}
              />
            ) : (
              <p className="font-medium text-success-strong">{item.correct_answer || "—"}</p>
            )}
          </div>
        </div>

        <hr className="border-line" />

        {/* 模块 + 错误原因 */}
        <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
          <div>
            <label htmlFor="review-module" className="mb-2 block text-sm font-medium text-secondary">所属模块</label>
            {editing ? (
              <select
                id="review-module"
                value={editData.module || "通用"}
                onChange={(e) => setEditData({ ...editData, module: e.target.value })}
                className={SELECT_CLASS}
              >
                {["自定义课程", "大模型学习", "Java 基础学习", "行测", "申论", "通用", "错题复盘"].map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            ) : (
              <Badge tone="neutral">{item.module}</Badge>
            )}
          </div>
          <div>
            <label htmlFor="review-error-reason" className="mb-2 block text-sm font-medium text-secondary">错误原因</label>
            {editing ? (
              <select
                id="review-error-reason"
                value={editData.error_reason || ""}
                onChange={(e) => setEditData({ ...editData, error_reason: e.target.value })}
                className={SELECT_CLASS}
              >
                <option value="">请选择</option>
                <option value="知识点不熟">知识点不熟</option>
                <option value="审题失误">审题失误</option>
                <option value="计算错误">计算错误</option>
                <option value="方法不当">方法不当</option>
                <option value="时间分配不合理">时间分配不合理</option>
                <option value="选项辨析不清">选项辨析不清</option>
              </select>
            ) : (
              <p className="text-sm text-secondary">{item.error_reason || "—"}</p>
            )}
          </div>
        </div>

        {/* AI 分析 */}
        <div>
          <label htmlFor="review-analysis" className="mb-2 block text-sm font-medium text-secondary">AI 分析</label>
          {editing ? (
            <Textarea
              id="review-analysis"
              value={editData.analysis || ""}
              onChange={(e) => setEditData({ ...editData, analysis: e.target.value })}
              rows={3}
              placeholder="输入 AI 分析内容..."
            />
          ) : (
            <p className="text-sm whitespace-pre-wrap text-secondary">
              {item.analysis || "暂无分析"}
            </p>
          )}
        </div>

        {/* 避免方法 */}
        <div>
          <label htmlFor="review-avoidance-tip" className="mb-2 block text-sm font-medium text-secondary">避免方法</label>
          {editing ? (
            <Textarea
              id="review-avoidance-tip"
              value={editData.avoidance_tip || ""}
              onChange={(e) => setEditData({ ...editData, avoidance_tip: e.target.value })}
              rows={2}
              placeholder="下次如何避免..."
            />
          ) : (
            <p className="text-sm whitespace-pre-wrap text-secondary">
              {item.avoidance_tip || "暂无"}
            </p>
          )}
        </div>

        {/* 时间信息 */}
        <div className="flex flex-wrap gap-x-6 gap-y-2 border-t border-line pt-3 text-xs text-muted">
          <span>创建：{new Date(item.created_at).toLocaleString("zh-CN")}</span>
          <span>更新：{new Date(item.updated_at).toLocaleString("zh-CN")}</span>
        </div>
      </Card>
    </div>
  );
}
