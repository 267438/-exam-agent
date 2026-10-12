import java.net.URI;
import java.net.http.*;
import java.time.Duration;

/** JDK 17 基础 HTTP 示例。仅显式运行本类时联网，不是完整 Agent/SDK。 */
public class HttpLlmDemo {
    static String required(String name) {
        String value = System.getenv(name);
        if (value == null || value.isBlank()) throw new IllegalArgumentException("Missing " + name);
        return value;
    }

    static String jsonString(String value) {
        var out = new StringBuilder("\"");
        for (char c : value.toCharArray()) {
            switch (c) {
                case '"' -> out.append("\\\"");
                case '\\' -> out.append("\\\\");
                case '\n' -> out.append("\\n");
                case '\r' -> out.append("\\r");
                case '\t' -> out.append("\\t");
                default -> { if (c < 32) out.append(String.format("\\u%04x", (int)c)); else out.append(c); }
            }
        }
        return out.append('"').toString();
    }

    public static void main(String[] args) throws Exception {
        String base = required("LEARNING_LLM_BASE_URL").replaceAll("/+$", "");
        String model = required("LEARNING_LLM_MODEL");
        String key = required("LEARNING_LLM_API_KEY");
        String prompt = args.length == 0 ? "用三句话解释什么是 Agent" : args[0];
        String body = "{\"model\":" + jsonString(model)
            + ",\"messages\":[{\"role\":\"user\",\"content\":" + jsonString(prompt) + "}]}";
        // JDK 17 的 HttpClient 还不是 AutoCloseable，不能放进 try-with-resources。
        // 本示例只发一次请求，进程结束后由运行时回收连接。
        HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
        var request = HttpRequest.newBuilder(URI.create(base + "/chat/completions"))
            .timeout(Duration.ofSeconds(60))
            .header("Authorization", "Bearer " + key).header("Content-Type", "application/json")
            .POST(HttpRequest.BodyPublishers.ofString(body)).build();
        var response = client.send(request, HttpResponse.BodyHandlers.ofString());
        if (response.statusCode() != 200) throw new IllegalStateException("HTTP " + response.statusCode());
        // 仅输出原始响应，尚不实现 JSON 反序列化、tool_calls 或业务校验。
        System.out.println(response.body());
    }
}
