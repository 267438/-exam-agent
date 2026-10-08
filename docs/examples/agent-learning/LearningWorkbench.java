import java.util.*;
import java.util.function.IntSupplier;
import java.util.function.Supplier;
import java.time.Duration;
import java.util.concurrent.*;

/** JDK 17，无第三方依赖。只运行 Mock，不使用 API Key 或真实工具。 */
public class LearningWorkbench {
    record ToolCall(String id, String name, String arguments) {}
    record Message(String role, String content, ToolCall call, String toolCallId) {}
    record Response(String text, ToolCall call) {}
    interface LlmClient { Response chat(List<Message> messages, Set<String> tools); }
    interface ToolExecutor { String execute(ToolCall call, String authenticatedUser); }
    record RunResult(String text, String stopReason, List<Message> messages) {}

    /** 单调时钟 + 整个任务的截止时间；模型和工具必须共享这份预算。 */
    static final class TimeBudget implements AutoCloseable {
        private final long started = System.nanoTime();
        private final long allowance;
        private final ExecutorService executor = Executors.newSingleThreadExecutor(task -> {
            Thread worker = new Thread(task, "learning-budget");
            worker.setDaemon(true);
            return worker;
        });

        TimeBudget(Duration duration) {
            allowance = duration.toNanos();
            if (allowance <= 0) throw new IllegalArgumentException("positive duration required");
        }

        <T> T call(Callable<T> action) throws InterruptedException, ExecutionException, TimeoutException {
            long remaining = allowance - (System.nanoTime() - started);
            if (remaining <= 0) throw new TimeoutException("task deadline");
            Future<T> future = executor.submit(action);
            try {
                return future.get(remaining, TimeUnit.NANOSECONDS);
            } finally {
                if (!future.isDone()) future.cancel(true);
            }
        }

        public void close() { executor.shutdownNow(); }
        // cancel 只是发出中断，不保证停止不响应中断的工具或撤销外部副作用。
        // 生产客户端仍须设置自己的超时/取消，并把写操作的幂等与审批放在执行层。
    }

    static RunResult run(LlmClient client, ToolExecutor tools, String user, int maxSteps) {
        return run(client, tools, user, maxSteps, Duration.ofSeconds(5));
    }

    static RunResult run(LlmClient client, ToolExecutor tools, String user, int maxSteps, Duration maxDuration) {
        if (maxSteps < 1) throw new IllegalArgumentException("maxSteps must be positive");
        var messages = new ArrayList<Message>();
        messages.add(new Message("user", "查询示例企业", null, null));
        try (var budget = new TimeBudget(maxDuration)) {
            for (int step = 0; step < maxSteps; step++) {
                Response response = budget.call(() -> client.chat(List.copyOf(messages), Set.of("lookupEnterprise")));
                if (response.call() == null) {
                    return new RunResult(response.text(), "completed", List.copyOf(messages));
                }
                ToolCall call = response.call();
                if (call.id() == null || call.id().isBlank()) {
                    return new RunResult("缺少调用 ID", "invalid_call", List.copyOf(messages));
                }
                // 保留完整 assistant 工具调用；工具结果引用同一个 ID。
                messages.add(new Message("assistant", null, call, null));
                String result;
                if (!"lookupEnterprise".equals(call.name())) {
                    result = "ERROR: unknown tool";
                } else {
                    result = budget.call(() -> tools.execute(call, user)); // 身份由认证层传入。
                }
                messages.add(new Message("tool", result, null, call.id()));
            }
            return new RunResult("未在步数预算内完成", "max_steps", List.copyOf(messages));
        } catch (TimeoutException e) {
            return new RunResult("任务截止时间已到；外部动作结果需核对", "deadline", List.copyOf(messages));
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return new RunResult("调用方取消任务", "cancelled", List.copyOf(messages));
        } catch (ExecutionException e) {
            return new RunResult("模型或工具失败", "call_error", List.copyOf(messages));
        }
    }

    record HttpOutcome(int status, String errorCode) {}

    static boolean retryable(HttpOutcome outcome) {
        // 429 必须同时检查错误体：这里仅允许练习中明确列出的临时限流类型。
        return (outcome.status() == 429 && outcome.errorCode() != null && Set.of("rate_limit_exceeded", "slow_down").contains(outcome.errorCode()))
            || outcome.status() == 500 || outcome.status() == 502 || outcome.status() == 503;
    }

    static HttpOutcome requestWithRetry(Supplier<HttpOutcome> request, int maxAttempts, List<Long> waits) {
        if (maxAttempts < 1 || maxAttempts > 10) throw new IllegalArgumentException("attempts: 1..10");
        for (int attempt = 0; ; attempt++) {
            HttpOutcome outcome = request.get();
            if (!retryable(outcome) || attempt == maxAttempts - 1) return outcome;
            waits.add(1000L << attempt); // Mock 只记录退避；真实实现还需 Retry-After、jitter、截止时间。
        }
    }

    // Mock 不实际等待；记录计划退避时间。真实调用还须尊重 Retry-After 和总耗时上限。
    static int requestWithRetry(IntSupplier request, int maxAttempts, List<Long> waits) {
        // 仅兼容旧的纯限流演示；真实客户端使用含 errorCode 的重载。
        return requestWithRetry(() -> new HttpOutcome(request.getAsInt(), "rate_limit_exceeded"), maxAttempts, waits).status();
    }

    record TokenBudget(int system, int history, int tools, int user, int outputReserve) {
        TokenBudget {
            if (system < 0 || history < 0 || tools < 0 || user < 0 || outputReserve < 0)
                throw new IllegalArgumentException("negative token count");
        }
        long total() { return (long) system + history + tools + user + outputReserve; }
        boolean fits(int contextLimit) {
            if (contextLimit < 1) throw new IllegalArgumentException("context limit");
            return total() <= contextLimit;
        }
        // 数值由适配模型的计数器提供，包含消息封装；outputReserve 含所需推理预算。
    }

    static boolean checkBudget(int inputTokens, int outputReserve, int contextLimit) {
        if (inputTokens < 0 || outputReserve < 0 || contextLimit < 1) throw new IllegalArgumentException();
        return (long) inputTokens + outputReserve <= contextLimit;
    }

    static double cosine(double[] a, double[] b) {
        if (a.length != b.length || a.length == 0) throw new IllegalArgumentException("dimensions");
        double dot = 0, aa = 0, bb = 0;
        for (int i = 0; i < a.length; i++) {
            if (!Double.isFinite(a[i]) || !Double.isFinite(b[i])) throw new IllegalArgumentException("non-finite");
            dot += a[i] * b[i]; aa += a[i] * a[i]; bb += b[i] * b[i];
        }
        if (aa == 0 || bb == 0) throw new IllegalArgumentException("zero vector");
        return dot / Math.sqrt(aa * bb);
    }

    static List<Integer> topK(double[] query, List<double[]> documents, int k) {
        if (k < 1) throw new IllegalArgumentException("k");
        return java.util.stream.IntStream.range(0, documents.size()).boxed()
            .sorted(Comparator.<Integer>comparingDouble(i -> cosine(query, documents.get(i))).reversed())
            .limit(k).toList();
    }

    static void check(boolean condition, String name) {
        if (!condition) throw new AssertionError(name);
        System.out.println("PASS " + name);
    }

    public static void main(String[] args) {
        LlmClient normal = (messages, tools) -> messages.size() == 1
            ? new Response(null, new ToolCall("call-1", "lookupEnterprise", "mock-enterprise"))
            : new Response("示例企业结果", null);
        ToolExecutor executor = (call, user) -> {
            if (!user.equals("authenticated-mock-user")) return "ERROR: owner";
            return "示例企业";
        };
        RunResult successful = run(normal, executor, "authenticated-mock-user", 3);
        check(successful.stopReason().equals("completed"), "normal agent path");
        check(successful.messages().get(1).call().id().equals(successful.messages().get(2).toolCallId()), "tool call ID pairing");
        System.out.println("EVIDENCE mock success=" + successful);
        LlmClient loop = (messages, tools) -> new Response(null, new ToolCall("loop", "lookupEnterprise", "same"));
        RunResult bounded = run(loop, executor, "authenticated-mock-user", 3);
        check(bounded.stopReason().equals("max_steps"), "bounded loop");
        System.out.println("EVIDENCE mock bounded=" + bounded);
        LlmClient unknown = (messages, tools) -> messages.size() == 1
            ? new Response(null, new ToolCall("bad", "deleteEverything", "")) : new Response("已受控拒绝", null);
        RunResult rejected = run(unknown, executor, "authenticated-mock-user", 2);
        check(rejected.messages().get(2).content().contains("unknown"), "unknown tool rejected");
        System.out.println("EVIDENCE mock unknown_tool=" + rejected);
        var waits = new ArrayList<Long>();
        int[] calls = {0};
        check(requestWithRetry(() -> { calls[0]++; return 401; }, 3, waits) == 401 && calls[0] == 1, "401 no retry");
        calls[0] = 0;
        check(requestWithRetry(() -> ++calls[0] < 3 ? 429 : 200, 3, waits) == 200 && waits.equals(List.of(1000L, 2000L)), "429 bounded backoff");
        check(!checkBudget(150_000, 2_000, 128_000) && checkBudget(100_000, 2_000, 128_000), "input and output budget");
        check(Math.abs(cosine(new double[]{1,0}, new double[]{1,0}) - 1) < 1e-9, "cosine same direction");
        check(cosine(new double[]{1,0}, new double[]{0,1}) == 0, "cosine orthogonal");
        check(cosine(new double[]{1,0}, new double[]{-1,0}) == -1, "cosine opposite");
        try { cosine(new double[]{0,0}, new double[]{1,0}); throw new AssertionError("zero vector accepted"); }
        catch (IllegalArgumentException expected) { check(true, "zero vector rejected"); }
        check(topK(new double[]{1,0}, List.of(new double[]{0,1}, new double[]{1,0}, new double[]{-1,0}), 2).equals(List.of(1,0)), "topK ranking");
        System.out.println("All Mock checks passed. No live API calls.");
    }
}
