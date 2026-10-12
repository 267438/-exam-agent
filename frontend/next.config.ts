import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  /**
   * Next.js 16 默认拦截「非 localhost 来源」对开发资源的请求：
   *   - `/_next/*` 的 chunk（浏览器以 CORS 模式加载，会带 Origin 头）
   *   - HMR WebSocket（/ _next/webpack-hmr）
   * 命中后返回 403 Unauthorized（WebSocket 升级直接被写坏，Chrome 报
   * net::ERR_INVALID_HTTP_RESPONSE），结果是 chunk 加载失败 → React 不 hydrate
   * → 页面永远停在 SSR 初始态「加载中…」。
   *
   * 因此用局域网 IP 打开 dev server 时，必须把该地址显式加入白名单。
   * localhost / *.localhost 已由 Next 默认放行，无需重复声明。
   * 换网段后请同步更新这里（通配符按 `.` 分段匹配）。
   */
  allowedDevOrigins: ["192.168.1.17", "192.168.1.*", "127.0.0.1"],
  async redirects() {
    return [
      {
        source: "/ai-learning",
        destination: "/public-courses/agent-learning",
        permanent: true,
      },
    ];
  },
};

export default nextConfig;
