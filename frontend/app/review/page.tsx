"use client";

import { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import {
  WrongQuestion,
  WrongQuestionCreate,
  WrongQuestionListResponse,
} from "@/types/review";
import HomeLink from "@/components/HomeLink";
import LogoutButton from "@/components/LogoutButton";
import {
  getWrongQuestions,
  createWrongQuestion,
  deleteWrongQuestion,
  updateWrongQuestion,
} from "@/services/reviewService";

const MODULES = ["全部", "行测", "申论", "通用", "错题复盘", "大模型学习"];
const MASTERY_LABELS: Record<number, string> = {
  0: "未掌握",
  1: "已复习",
  2: "已掌握",
};
const MASTERY_COLORS: Record<number, string> = {
  0: "bg-red-100 text-red-700",
  1: "bg-yellow-100 text-yellow-700",
  2: "bg-green-100 text-green-700",
};

export default function ReviewPage() {
  const [data, setData] = useState<WrongQuestionListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // 筛选状态
  const [filterModule, setFilterModule] = useState("全部");
  const [filterMastery, setFilterMastery] = useState<number | undefined>(undefined);
  const [page, setPage] = useState(1);

  // 新增表单
  const [showForm, setShowForm] = useState(false);
  const [formData, setFormData] = useState<WrongQuestionCreate>({
    question: "",
    user_answer: "",
    correct_answer: "",
    module: "行测",
    error_reason: "",
    analysis: "",
    avoidance_tip: "",
  });

  const fetchData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await getWrongQuestions({
        module: filterModule === "全部" ? undefined : filterModule,
        mastery_level: filterMastery as 0 | 1 | 2 | undefined,
        page,
        page_size: 20,
      });
      setData(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载失败");
    } finally {
      setLoading(false);
    }
  }, [filterModule, filterMastery, page]);

  useEffect(() => {
    fetchData();
  }, [fetchData]);

  // 重置页码
  useEffect(() => {
    setPage(1);
  }, [filterModule, filterMastery]);

  const handleCreate = async () => {
    if (!formData.question.trim()) return;
    try {
      await createWrongQuestion(formData);
      setShowForm(false);
      setFormData({
        question: "",
        user_answer: "",
        correct_answer: "",
        module: "行测",
        error_reason: "",
        analysis: "",
        avoidance_tip: "",
      });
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
    const nextLevel = ((item.mastery_level + 1) % 3) as 0 | 1 | 2;
    try {
      await updateWrongQuestion(item.id, { mastery_level: nextLevel });
      fetchData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "更新失败");
    }
  };

  const totalPages = data ? Math.ceil(data.total / data.page_size) : 0;

  return (
    <div className="flex h-screen bg-gray-50">
      {/* 侧边栏 */}
      <aside className="w-64 bg-white border-r border-gray-200 flex flex-col p-4 gap-4">
        <h1 className="text-xl font-bold text-gray-800">📚 考公 Agent</h1>
        <hr className="border-gray-200" />
        <nav className="flex flex-col gap-2">
          <HomeLink className="block px-4 py-2 text-sm text-gray-600 rounded-lg hover:bg-gray-100 transition-colors" />
          <Link
            href="/chat"
            className="px-4 py-2 text-sm text-gray-600 rounded-lg hover:bg-gray-100 transition-colors"
          >
            💬 智能对话
          </Link>
          <Link
            href="/ai-learning"
            className="px-4 py-2 text-sm text-gray-600 rounded-lg hover:bg-gray-100 transition-colors"
          >
            🧠 大模型学习
          </Link>
          <Link
            href="/review"
            className="px-4 py-2 text-sm text-blue-600 bg-blue-50 rounded-lg font-medium"
          >
            📝 错题本
          </Link>
          <Link
            href="/courses"
            className="px-4 py-2 text-sm text-gray-600 rounded-lg hover:bg-gray-100 transition-colors"
          >
            🎓 自定义课程
          </Link>
        </nav>
        <div className="mt-auto text-xs text-gray-400 space-y-2">
          <p>胡小冬的专属考公助手</p>
          <p>错题总数：{data?.total ?? 0}</p>
          <LogoutButton className="text-xs text-gray-500 hover:text-red-600 transition-colors" />
        </div>
      </aside>

      {/* 主内容区 */}
      <main className="flex-1 flex flex-col overflow-hidden">
        {/* 顶栏：筛选 + 新增按钮 */}
        <header className="bg-white border-b border-gray-200 px-6 py-4 flex items-center gap-4 flex-shrink-0">
          <h2 className="text-lg font-semibold text-gray-800 mr-auto">错题本</h2>

          {/* 模块筛选 */}
          <select
            value={filterModule}
            onChange={(e) => setFilterModule(e.target.value)}
            className="px-3 py-1.5 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          >
            {MODULES.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>

          {/* 掌握状态筛选 */}
          <select
            value={filterMastery === undefined ? "all" : filterMastery}
            onChange={(e) =>
              setFilterMastery(e.target.value === "all" ? undefined : Number(e.target.value))
            }
            className="px-3 py-1.5 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          >
            <option value="all">全部状态</option>
            <option value="0">未掌握</option>
            <option value="1">已复习</option>
            <option value="2">已掌握</option>
          </select>

          <button
            onClick={() => setShowForm(!showForm)}
            className="px-4 py-1.5 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700 transition-colors"
          >
            {showForm ? "取消" : "+ 新增错题"}
          </button>
        </header>

        {/* 新增表单 */}
        {showForm && (
          <div className="bg-white border-b border-gray-200 px-6 py-4 flex-shrink-0">
            <div className="grid grid-cols-2 gap-4">
              <div className="col-span-2">
                <label className="block text-sm font-medium text-gray-600 mb-1">
                  题目内容 <span className="text-red-500">*</span>
                </label>
                <textarea
                  value={formData.question}
                  onChange={(e) => setFormData({ ...formData, question: e.target.value })}
                  rows={3}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder="输入题目内容..."
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-600 mb-1">用户答案</label>
                <input
                  value={formData.user_answer}
                  onChange={(e) => setFormData({ ...formData, user_answer: e.target.value })}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-600 mb-1">正确答案</label>
                <input
                  value={formData.correct_answer}
                  onChange={(e) => setFormData({ ...formData, correct_answer: e.target.value })}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-600 mb-1">所属模块</label>
                <select
                  value={formData.module}
                  onChange={(e) => setFormData({ ...formData, module: e.target.value })}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  {MODULES.filter((m) => m !== "全部").map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-600 mb-1">错误原因</label>
                <select
                  value={formData.error_reason}
                  onChange={(e) => setFormData({ ...formData, error_reason: e.target.value })}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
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
              <div className="col-span-2">
                <label className="block text-sm font-medium text-gray-600 mb-1">避免方法</label>
                <input
                  value={formData.avoidance_tip}
                  onChange={(e) => setFormData({ ...formData, avoidance_tip: e.target.value })}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder="下次如何避免类似错误..."
                />
              </div>
            </div>
            <div className="mt-4 flex gap-2">
              <button
                onClick={handleCreate}
                disabled={!formData.question.trim()}
                className="px-6 py-2 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
              >
                保存
              </button>
              <button
                onClick={() => setShowForm(false)}
                className="px-6 py-2 text-gray-600 border border-gray-300 text-sm rounded-lg hover:bg-gray-50 transition-colors"
              >
                取消
              </button>
            </div>
          </div>
        )}

        {/* 错误提示 */}
        {error && (
          <div className="mx-6 mt-4 px-4 py-2 bg-red-50 border border-red-200 rounded-lg text-red-600 text-sm flex-shrink-0">
            ❌ {error}
            <button onClick={() => setError(null)} className="ml-2 text-red-400 hover:text-red-600">
              ×
            </button>
          </div>
        )}

        {/* 列表 */}
        <div className="flex-1 overflow-y-auto p-6">
          {loading ? (
            <div className="flex items-center justify-center h-40 text-gray-400">加载中...</div>
          ) : !data || data.items.length === 0 ? (
            <div className="flex items-center justify-center h-40 text-gray-400">
              <div className="text-center">
                <p className="text-3xl mb-2">📭</p>
                <p>暂无错题记录</p>
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              {data.items.map((item) => (
                <div
                  key={item.id}
                  className="bg-white rounded-xl border border-gray-200 p-4 hover:shadow-sm transition-shadow"
                >
                  <div className="flex items-start gap-3">
                    {/* 掌握状态按钮 */}
                    <button
                      onClick={() => handleMasteryToggle(item)}
                      className={`px-2 py-0.5 text-xs rounded-full font-medium flex-shrink-0 mt-0.5 ${MASTERY_COLORS[item.mastery_level]}`}
                      title="点击切换掌握状态"
                    >
                      {MASTERY_LABELS[item.mastery_level]}
                    </button>

                    {/* 题目内容 */}
                    <div className="flex-1 min-w-0">
                      <p className="text-sm text-gray-800 line-clamp-2">{item.question}</p>
                      <div className="flex items-center gap-3 mt-2 text-xs text-gray-400">
                        <span className="px-1.5 py-0.5 bg-gray-100 rounded">{item.module}</span>
                        {item.error_reason && <span>原因: {item.error_reason}</span>}
                        {item.user_answer && <span>我的答案: {item.user_answer}</span>}
                        {item.correct_answer && (
                          <span className="text-green-600">正确: {item.correct_answer}</span>
                        )}
                        <span>{new Date(item.created_at).toLocaleDateString("zh-CN")}</span>
                      </div>
                    </div>

                    {/* 操作按钮 */}
                    <div className="flex gap-2 flex-shrink-0">
                      <Link
                        href={`/review/${item.id}`}
                        className="px-3 py-1 text-xs text-blue-600 border border-blue-200 rounded-lg hover:bg-blue-50 transition-colors"
                      >
                        详情
                      </Link>
                      <button
                        onClick={() => handleDelete(item.id)}
                        className="px-3 py-1 text-xs text-red-600 border border-red-200 rounded-lg hover:bg-red-50 transition-colors"
                      >
                        删除
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* 分页 */}
        {totalPages > 1 && (
          <div className="bg-white border-t border-gray-200 px-6 py-3 flex items-center justify-between flex-shrink-0">
            <span className="text-sm text-gray-500">
              第 {page}/{totalPages} 页，共 {data?.total} 条
            </span>
            <div className="flex gap-2">
              <button
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
                className="px-3 py-1 text-sm border border-gray-300 rounded-lg disabled:opacity-50 hover:bg-gray-50"
              >
                上一页
              </button>
              <button
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
                className="px-3 py-1 text-sm border border-gray-300 rounded-lg disabled:opacity-50 hover:bg-gray-50"
              >
                下一页
              </button>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
