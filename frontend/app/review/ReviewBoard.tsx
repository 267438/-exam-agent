"use client";

/**
 * 错题本列表（CHG-032）。
 *
 * 骨架变化：原先自带左侧全局导航栏，现由 AppShell 的顶栏承担，
 * 本页因此退化为 standard 模式的居中内容页（筛选工具栏 + 列表 + 分页）。
 */

import { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import {
  WrongQuestion,
  WrongQuestionCreate,
  WrongQuestionListResponse,
} from "@/types/review";
import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Button, { buttonClasses } from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Input from "@/components/ui/Input";
import PageHeader from "@/components/ui/PageHeader";
import Spinner from "@/components/ui/Spinner";
import Textarea from "@/components/ui/Textarea";
import {
  getWrongQuestions,
  createWrongQuestion,
  deleteWrongQuestion,
  updateWrongQuestion,
} from "@/services/reviewService";

const MODULES = ["全部", "考公专项", "自定义课程", "大模型学习", "Java 基础学习", "行测", "申论", "通用", "错题复盘"];
const MASTERY_LABELS: Record<number, string> = {
  0: "未掌握",
  1: "已复习",
  2: "已掌握",
};
/** 掌握程度是状态语义，用 Badge 的语义色调表达 */
const MASTERY_TONES: Record<number, "red" | "amber" | "green"> = {
  0: "red",
  1: "amber",
  2: "green",
};

/** 原生 select 的统一外观（本期不做 Select 原语，见设计文档第五节） */
const SELECT_CLASS =
  "min-h-11 rounded-md border border-line-strong bg-surface px-3 py-1.5 text-base text-ink sm:text-sm " +
  "outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20";

const EMPTY_FORM: WrongQuestionCreate = {
  question: "",
  user_answer: "",
  correct_answer: "",
  module: "自定义课程",
  error_reason: "",
  analysis: "",
  avoidance_tip: "",
};

export default function ReviewBoard({ dueOnly = false }: { dueOnly?: boolean }) {
  const [data, setData] = useState<WrongQuestionListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // 筛选状态
  const [filterModule, setFilterModule] = useState("全部");
  const [filterMastery, setFilterMastery] = useState<number | undefined>(undefined);
  const [page, setPage] = useState(1);
  const [pageFor, setPageFor] = useState("全部:");
  const [pendingMasteryId, setPendingMasteryId] = useState<number | null>(null);
  const filterKey = `${filterModule}:${filterMastery ?? "all"}`;
  if (pageFor !== filterKey) {
    setPageFor(filterKey);
    setPage(1);
  }

  // 新增表单
  const [showForm, setShowForm] = useState(false);
  const [formData, setFormData] = useState<WrongQuestionCreate>(EMPTY_FORM);

  const fetchData = useCallback(async () => {
    try {
      const result = await getWrongQuestions({
        module: filterModule === "全部" ? undefined : filterModule,
        mastery_level: filterMastery as 0 | 1 | 2 | undefined,
        due: dueOnly ? 1 : undefined,
        page,
        page_size: 20,
      });
      setData(result);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载失败");
    } finally {
      setLoading(false);
    }
  }, [filterModule, filterMastery, page, dueOnly]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const result = await getWrongQuestions({
          module: filterModule === "全部" ? undefined : filterModule,
          mastery_level: filterMastery as 0 | 1 | 2 | undefined,
          due: dueOnly ? 1 : undefined,
          page,
          page_size: 20,
        });
        if (cancelled) return;
        setData(result);
        setError(null);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "加载失败");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [filterModule, filterMastery, page, dueOnly]);

  const handleCreate = async () => {
    if (!formData.question.trim()) return;
    try {
      await createWrongQuestion(formData);
      setShowForm(false);
      setFormData(EMPTY_FORM);
      fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "创建失败");
    }
  };

  const handleDelete = async (id: number) => {
    if (!confirm("确定删除这条错题记录吗？")) return;
    try {
      await deleteWrongQuestion(id);
      fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除失败");
    }
  };

  const handleMasteryToggle = async (item: WrongQuestion) => {
    if (pendingMasteryId != null) return;
    const nextLevel = ((item.mastery_level + 1) % 3) as 0 | 1 | 2;
    setPendingMasteryId(item.id);
    try {
      await updateWrongQuestion(item.id, { mastery_level: nextLevel });
      await fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "更新失败");
    } finally {
      setPendingMasteryId(null);
    }
  };

  const totalPages = data ? Math.ceil(data.total / data.page_size) : 0;

  return (
    <div className="space-y-5">
      <PageHeader
        title="错题本"
        description={`${
          dueOnly ? "已到复习日、尚未掌握的学习错题" : "错题归档 · LLM 复盘分析 · 掌握度追踪"
        }${data ? `（共 ${data.total} 条）` : ""}`}
      />

      {(filterModule === "考公专项" || data?.items.some(item => item.module === "考公专项")) && <Banner>考公专项的掌握标记是人工自评，不改变独立首答或隔天验证结果。<Link className="ml-2 underline" href="/exam">查看专项证据与到期任务</Link></Banner>}

      {/* 筛选工具栏 */}
      <div className="flex flex-wrap items-center gap-3">
        <select
          aria-label="按模块筛选"
          value={filterModule}
          onChange={(e) => {
            setLoading(true);
            setFilterModule(e.target.value);
          }}
          className={SELECT_CLASS}
        >
          {MODULES.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>

        <select
          aria-label="按掌握状态筛选"
          value={filterMastery === undefined ? "all" : filterMastery}
          onChange={(e) => {
            setLoading(true);
            setFilterMastery(e.target.value === "all" ? undefined : Number(e.target.value));
          }}
          className={SELECT_CLASS}
        >
          <option value="all">全部状态</option>
          <option value="0">未掌握</option>
          <option value="1">已复习</option>
          <option value="2">已掌握</option>
        </select>

        <Button
          variant={showForm ? "secondary" : "primary"}
          size="sm"
          className="ml-auto"
          onClick={() => setShowForm(!showForm)}
        >
          {showForm ? "取消" : "+ 新增错题"}
        </Button>
      </div>

      {/* 新增表单 */}
      {showForm && (
        <Card title="新增错题">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="col-span-1 sm:col-span-2">
              <label htmlFor="wrong-question" className="mb-1.5 block text-sm font-medium text-secondary">
                题目内容 <span className="text-danger">*</span>
              </label>
              <Textarea
                id="wrong-question"
                value={formData.question}
                onChange={(e) => setFormData({ ...formData, question: e.target.value })}
                rows={3}
                placeholder="输入题目内容..."
              />
            </div>
            <div>
              <label htmlFor="wrong-user-answer" className="mb-1.5 block text-sm font-medium text-secondary">用户答案</label>
              <Input
                id="wrong-user-answer"
                value={formData.user_answer}
                onChange={(e) => setFormData({ ...formData, user_answer: e.target.value })}
              />
            </div>
            <div>
              <label htmlFor="wrong-correct-answer" className="mb-1.5 block text-sm font-medium text-secondary">正确答案</label>
              <Input
                id="wrong-correct-answer"
                value={formData.correct_answer}
                onChange={(e) => setFormData({ ...formData, correct_answer: e.target.value })}
              />
            </div>
            <div>
              <label htmlFor="wrong-module" className="mb-1.5 block text-sm font-medium text-secondary">所属模块</label>
              <select
                id="wrong-module"
                value={formData.module}
                onChange={(e) => setFormData({ ...formData, module: e.target.value })}
                className={`w-full ${SELECT_CLASS}`}
              >
                {MODULES.filter((m) => m !== "全部").map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="wrong-error-reason" className="mb-1.5 block text-sm font-medium text-secondary">错误原因</label>
              <select
                id="wrong-error-reason"
                value={formData.error_reason}
                onChange={(e) => setFormData({ ...formData, error_reason: e.target.value })}
                className={`w-full ${SELECT_CLASS}`}
              >
                <option value="">请选择</option>
                <option value="知识点不熟">知识点不熟</option>
                <option value="审题失误">审题失误</option>
                <option value="计算错误">计算错误</option>
                <option value="方法不当">方法不当</option>
                <option value="时间分配不合理">时间分配不合理</option>
                <option value="选项辨析不清">选项辨析不清</option>
              </select>
            </div>
            <div className="col-span-1 sm:col-span-2">
              <label htmlFor="wrong-avoidance-tip" className="mb-1.5 block text-sm font-medium text-secondary">避免方法</label>
              <Input
                id="wrong-avoidance-tip"
                value={formData.avoidance_tip}
                onChange={(e) => setFormData({ ...formData, avoidance_tip: e.target.value })}
                placeholder="下次如何避免类似错误..."
              />
            </div>
          </div>
          <div className="mt-4 flex gap-2">
            <Button onClick={handleCreate} disabled={!formData.question.trim()}>
              保存
            </Button>
            <Button variant="secondary" onClick={() => setShowForm(false)}>
              取消
            </Button>
          </div>
        </Card>
      )}

      {error && (
        <Banner tone="danger" onDismiss={() => setError(null)}>
          {error}
        </Banner>
      )}

      {/* 列表 */}
      {loading ? (
        <div className="flex h-40 items-center justify-center gap-2 text-sm text-muted">
          <Spinner size="md" />
          加载中…
        </div>
      ) : !data ? null : data.items.length === 0 ? (
        <div className="flex h-40 items-center justify-center text-muted">
          <div className="text-center">
            <p className="mb-2 text-3xl">📭</p>
            <p className="text-sm">暂无错题记录</p>
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          {data.items.map((item) => (
            <div
              key={item.id}
              className="rounded-lg border border-line bg-surface p-4 transition-[border-color,background-color,transform] hover:-translate-y-0.5 hover:border-primary hover:bg-hover"
            >
              <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:gap-3">
                {/* 掌握状态：整块可点，点击循环切换 */}
                <button
                  type="button"
                  onClick={() => handleMasteryToggle(item)}
                  title="点击切换掌握状态"
                  aria-label={`当前${MASTERY_LABELS[item.mastery_level]}，点击切换为${MASTERY_LABELS[(item.mastery_level + 1) % 3]}`}
                  disabled={pendingMasteryId != null}
                  className="self-start rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 disabled:cursor-wait disabled:opacity-60 sm:mt-0.5 sm:shrink-0"
                >
                  <Badge tone={MASTERY_TONES[item.mastery_level]}>
                    {item.module === "考公专项" ? "人工自评：" : ""}{MASTERY_LABELS[item.mastery_level]}
                  </Badge>
                </button>

                {/* 题目内容 */}
                <div className="min-w-0 flex-1">
                  <p className="line-clamp-2 text-[15px] leading-7 text-ink">{item.question}</p>
                  <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-muted">
                    <Badge tone="neutral">{item.module}</Badge>
                    {item.error_reason && <span>原因: {item.error_reason}</span>}
                    {item.user_answer && <span>我的答案: {item.user_answer}</span>}
                    {item.correct_answer && (
                      <span className="text-success-strong">正确: {item.correct_answer}</span>
                    )}
                    <span>{new Date(item.created_at).toLocaleDateString("zh-CN")}</span>
                  </div>
                </div>

                {/* 操作 */}
                <div className="flex shrink-0 gap-2 self-end sm:self-auto">
                  <Link
                    href={`/review/${item.id}`}
                    className={buttonClasses({ variant: "secondary", size: "sm" })}
                  >
                    详情
                  </Link>
                  <Button
                    variant="danger-ghost"
                    size="sm"
                    onClick={() => handleDelete(item.id)}
                  >
                    删除
                  </Button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* 分页 */}
      {totalPages > 1 && (
        <div className="flex items-center justify-between">
          <span className="text-sm text-secondary">
            第 {page}/{totalPages} 页，共 {data?.total} 条
          </span>
          <div className="flex gap-2">
            <Button
              variant="secondary"
              size="sm"
              disabled={page <= 1}
              onClick={() => {
                setLoading(true);
                setPage((p) => p - 1);
              }}
            >
              上一页
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={page >= totalPages}
              onClick={() => {
                setLoading(true);
                setPage((p) => p + 1);
              }}
            >
              下一页
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
