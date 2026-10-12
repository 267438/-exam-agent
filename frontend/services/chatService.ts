/**
 * 聊天服务 —— CHG-010 改为同源 BFF 代理。
 *
 * 流式请求走 `/api/proxy/chat/stream`：Cookie 自动携带，
 * 由 Next Route Handler 附 Bearer 令牌转发到后端，并把 SSE 流原样透传。
 */

import { ChatRequest } from "@/types/chat";
import { requestStream } from "./http";

/**
 * 发送聊天消息并流式接收回复（SSE）。
 *
 * @param request 聊天请求参数
 * @param onChunk 每收到一个文本片段时的回调
 * @param onDone 流结束时的回调，参数为完整回复文本
 */
export async function sendChatMessageStream(
  request: ChatRequest,
  onChunk: (text: string) => void,
  onDone: (fullText: string) => void,
): Promise<void> {
  const response = await requestStream("chat/stream", request, "请求失败");

  const reader = response.body?.getReader();
  if (!reader) throw new Error("无法读取响应流");

  const decoder = new TextDecoder();
  let fullText = "";
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });

    // 按 SSE 协议解析：每条消息以 \n\n 分隔
    const lines = buffer.split("\n\n");
    buffer = lines.pop() || ""; // 最后一段可能不完整，留到下次处理

    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed.startsWith("data: ")) continue;

      const data = trimmed.slice(6); // 去掉 "data: " 前缀
      if (data === "[DONE]") {
        onDone(fullText);
        return;
      }

      try {
        const parsed = JSON.parse(data);
        if (parsed.error) {
          throw new Error(parsed.error);
        }
        if (parsed.text) {
          fullText += parsed.text;
          onChunk(parsed.text);
        }
      } catch (err) {
        if (err instanceof SyntaxError) {
          continue;
        }
        throw err;
      }
    }
  }

  // 流正常结束但未收到 [DONE] 时也完成回调
  onDone(fullText);
}
