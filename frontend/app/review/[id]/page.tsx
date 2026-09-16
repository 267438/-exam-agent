"use client";

import { useState, useEffect } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import LogoutButton from "@/components/LogoutButton";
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
const MASTERY_COLORS: Record<number, string> = {
  0: "bg-red-100 text-red-700 border-red-200",
  1: "bg-yellow-100 text-yellow-700 border-yellow-200",
  2: "bg-green-100 text-green-700 border-green-200",
};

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

  if (loading) {
    return (
      <div className="flex items-center justify-center h-screen bg-gray-50 text-gray-400">
        加载中...
      </div>
    );
  }

  if (error && !item) {
    return (
      <div className="flex items-center justify-center h-screen bg-gray-50">
        <div className="text-center">
          <p className="text-red-500 mb-4">{error}</p>
          <Link href="/review" className="text-blue-600 hover:underline">
            返回错题本
          </Link>
        </div>
      </div>
    );
  }

  if (!item) return null;

  return (
    <div className="flex h-screen bg-gray-50">
      {/* 侧边栏 */}
      <aside className="w-64 bg-white border-r border-gray-200 flex flex-col p-4 gap-4">
        <h1 className="text-xl font-bold text-gray-800">📚 考公 Agent</h1>
        <hr className="border-gray-200" />
        <nav className="flex flex-col gap-2">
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
        </nav>
        <div className="mt-auto text-xs text-gray-400 space-y-2">
          <p>胡小冬的专属考公助手</p>
          <LogoutButton className="text-xs text-gray-500 hover:text-red-600 transition-colors" />
        </div>
      </aside>

      {/* 主内容 */}
      <main className="flex-1 overflow-y-auto">
        <div className="max-w-3xl mx-auto p-6">
          {/* 顶栏 */}
          <div className="flex items-center gap-4 mb-6">
            <Link
              href="/review"
              className="text-gray-500 hover:text-gray-700 text-sm"
            >
              ← 返回列表
            </Link>
            <Link
              href="/"
              className="text-gray-500 hover:text-gray-700 text-sm"
            >
              🏠 首页
            </Link>
            <div className="flex-1" />
            {/* 掌握状态切换 */}
            <div className="flex gap-1">
              {([0, 1, 2] as const).map((level) => (
                <button
                  key={level}
                  onClick={() => handleMasteryChange(level)}
                  className={`px-3 py-1 text-xs rounded-full border font-medium transition-colors ${
                    item.mastery_level === level
                      ? MASTERY_COLORS[level]
                      : "bg-gray-50 text-gray-400 border-gray-200"
                  }`}
                >
                  {MASTERY_LABELS[level]}
                </button>
              ))}
            </div>
            <button
              onClick={() => setEditing(!editing)}
              className={`px-4 py-1.5 text-sm rounded-lg transition-colors ${
                editing
                  ? "bg-blue-600 text-white hover:bg-blue-700"
                  : "text-blue-600 border border-blue-200 hover:bg-blue-50"
              }`}
            >
              {editing ? "保存" : "编辑"}
            </button>
            <button
              onClick={handleDelete}
              className="px-4 py-1.5 text-sm text-red-600 border border-red-200 rounded-lg hover:bg-red-50 transition-colors"
            >
              删除
            </button>
          </div>

          {error && (
            <div className="mb-4 px-4 py-2 bg-red-50 border border-red-200 rounded-lg text-red-600 text-sm">
              ❌ {error}
            </div>
          )}

          {/* 详情卡片 */}
          <div className="bg-white rounded-xl border border-gray-200 p-6 space-y-6">
            {/* 题目 */}
            <div>
              <label className="block text-sm font-medium text-gray-500 mb-2">题目内容</label>
              {editing ? (
                <textarea
                  value={editData.question || ""}
                  onChange={(e) => setEditData({ ...editData, question: e.target.value })}
                  rows={4}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              ) : (
                <p className="text-gray-800 whitespace-pre-wrap leading-relaxed">
                  {item.question}
                </p>
              )}
            </div>

            <hr className="border-gray-100" />

            {/* 答案对比 */}
            <div className="grid grid-cols-2 gap-6">
              <div>
                <label className="block text-sm font-medium text-gray-500 mb-2">我的答案</label>
                {editing ? (
                  <input
                    value={editData.user_answer || ""}
                    onChange={(e) => setEditData({ ...editData, user_answer: e.target.value })}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                ) : (
                  <p className="text-red-600 font-medium">{item.user_answer || "—"}</p>
                )}
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-500 mb-2">正确答案</label>
                {editing ? (
                  <input
                    value={editData.correct_answer || ""}
                    onChange={(e) => setEditData({ ...editData, correct_answer: e.target.value })}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                ) : (
                  <p className="text-green-600 font-medium">{item.correct_answer || "—"}</p>
                )}
              </div>
            </div>

            <hr className="border-gray-100" />

            {/* 模块 + 错误原因 */}
            <div className="grid grid-cols-2 gap-6">
              <div>
                <label className="block text-sm font-medium text-gray-500 mb-2">所属模块</label>
                {editing ? (
                  <select
                    value={editData.module || "通用"}
                    onChange={(e) => setEditData({ ...editData, module: e.target.value })}
                    className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  >
                    {["行测", "申论", "通用", "错题复盘"].map((m) => (
                      <option key={m} value={m}>
                        {m}
                      </option>
                    ))}
                  </select>
                ) : (
                  <span className="px-2 py-1 bg-gray-100 rounded text-sm text-gray-700">
                    {item.module}
                  </span>
                )}
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-500 mb-2">错误原因</label>
                {editing ? (
                  <select
                    value={editData.error_reason || ""}
                    onChange={(e) => setEditData({ ...editData, error_reason: e.target.value })}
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
                ) : (
                  <p className="text-gray-700 text-sm">{item.error_reason || "—"}</p>
                )}
              </div>
            </div>

            {/* AI 分析 */}
            <div>
              <label className="block text-sm font-medium text-gray-500 mb-2">AI 分析</label>
              {editing ? (
                <textarea
                  value={editData.analysis || ""}
                  onChange={(e) => setEditData({ ...editData, analysis: e.target.value })}
                  rows={3}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder="输入 AI 分析内容..."
                />
              ) : (
                <p className="text-gray-700 text-sm whitespace-pre-wrap">
                  {item.analysis || "暂无分析"}
                </p>
              )}
            </div>

            {/* 避免方法 */}
            <div>
              <label className="block text-sm font-medium text-gray-500 mb-2">避免方法</label>
              {editing ? (
                <textarea
                  value={editData.avoidance_tip || ""}
                  onChange={(e) => setEditData({ ...editData, avoidance_tip: e.target.value })}
                  rows={2}
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  placeholder="下次如何避免..."
                />
              ) : (
                <p className="text-gray-700 text-sm whitespace-pre-wrap">
                  {item.avoidance_tip || "暂无"}
                </p>
              )}
            </div>

            {/* 时间信息 */}
            <div className="flex gap-6 text-xs text-gray-400 pt-2 border-t border-gray-100">
              <span>创建：{new Date(item.created_at).toLocaleString("zh-CN")}</span>
              <span>更新：{new Date(item.updated_at).toLocaleString("zh-CN")}</span>
            </div>
          </div>

          {/* 编辑模式下的保存按钮 */}
          {editing && (
            <div className="mt-4 flex gap-2">
              <button
                onClick={handleSave}
                className="px-6 py-2 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700 transition-colors"
              >
                保存修改
              </button>
              <button
                onClick={() => {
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
                }}
                className="px-6 py-2 text-gray-600 border border-gray-300 text-sm rounded-lg hover:bg-gray-50 transition-colors"
              >
                取消
              </button>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
