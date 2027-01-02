const ALLOWED_PATHS = [
  {method: "GET", pattern: /^\/public\/(summary|datasets|observations|site-content|ai-report\/latest)$/},
  {method: "GET", pattern: /^\/report\/latest$/},
  {method: "GET", pattern: /^\/health$/},
  {method: "GET", pattern: /^\/forum\/threads$/},
  {method: "POST", pattern: /^\/auth\/(forum-register|login|verify-email)$/},
  {method: "POST", pattern: /^\/auth\/exchange$/},
  {method: "GET", pattern: /^\/auth\/(me|forum-applications)$/},
  {method: "GET", pattern: /^\/auth\/(discord|google)\/(start|callback)$/},
  {method: "POST", pattern: /^\/auth\/forum-applications\/\d+\/approve$/},
  {method: "POST", pattern: /^\/search$/},
  {method: "POST", pattern: /^\/forum\/threads$/},
  {method: "POST", pattern: /^\/forum\/threads\/[^/]+\/replies$/},
];

const API_ORIGIN = "https://api.fisheries-ai.my.id";
const STATIC_ORIGIN = "https://raw.githubusercontent.com/yassirkantor-dev/fisheries-ai/refs/heads/main/docs";

const STATIC_FILES = new Set([
  "/",
  "/index.html",
  "/dashboard",
  "/dashboard.html",
  "/forum",
  "/forum.html",
  "/saweria/",
  "/api-config.js",
  "/data.js",
  "/kkp-consumption.js",
  "/site.js",
  "/assets/bang-ikan.png",
]);

function contentType(path) {
  if (path.endsWith(".html") || path === "/" || path === "/forum" || path === "/dashboard" || path === "/saweria/") {
    return "text/html; charset=utf-8";
  }
  if (path.endsWith(".js")) return "text/javascript; charset=utf-8";
  if (path.endsWith(".png")) return "image/png";
  if (path.endsWith(".css")) return "text/css; charset=utf-8";
  return "application/octet-stream";
}

export default {
  async fetch(request) {
    const incoming = new URL(request.url);
    if (request.method === "OPTIONS") {
      const origin = request.headers.get("Origin");
      if (origin !== "https://fisheries-ai.my.id") {
        return new Response(null, {status: 403});
      }
      return new Response(null, {
        status: 204,
        headers: {
          "Access-Control-Allow-Origin": origin,
          "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
          "Access-Control-Allow-Headers": "Authorization, Content-Type",
          "Access-Control-Max-Age": "600",
          "Vary": "Origin",
        },
      });
    }
    const isApiRoute = ALLOWED_PATHS.some(route =>
      route.method === request.method && route.pattern.test(incoming.pathname)
    );
    if (!isApiRoute) {
      let staticPath = incoming.pathname;
      if (staticPath === "/") staticPath = "/index.html";
      if (staticPath === "/forum") staticPath = "/forum.html";
      if (staticPath === "/dashboard") staticPath = "/dashboard.html";
      if (staticPath === "/saweria/") staticPath = "/saweria/index.html";
      if (!STATIC_FILES.has(incoming.pathname)) {
        return Response.json({detail: "Rute publik tidak ditemukan."}, {status: 404});
      }
      try {
        const upstream = await fetch(STATIC_ORIGIN + staticPath, {
          headers: { "Cache-Control": "no-cache" },
        });
        if (!upstream.ok) {
          return Response.json({detail: "Halaman publik tidak dapat dimuat."}, {status: 502});
        }
        const headers = new Headers(upstream.headers);
        headers.delete("Content-Security-Policy");
        headers.delete("X-Frame-Options");
        headers.delete("X-Content-Type-Options");
        headers.set("Content-Type", contentType(incoming.pathname));
        headers.set("Cache-Control", "no-cache");
        headers.set("X-Content-Type-Options", "nosniff");
        headers.set(
          "Content-Security-Policy",
          "default-src 'self'; script-src 'self' 'unsafe-inline' https://static.cloudflareinsights.com; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; connect-src 'self' https://api.fisheries-ai.my.id; font-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        );
        headers.set("Referrer-Policy", "strict-origin-when-cross-origin");
        return new Response(upstream.body, {status: 200, headers});
      } catch {
        return Response.json({detail: "Halaman publik tidak dapat dijangkau."}, {status: 502});
      }
    }

    const target = new URL(incoming.pathname + incoming.search, API_ORIGIN);
    try {
      const upstream = await fetch(new Request(target, request));
      const headers = new Headers(upstream.headers);
      headers.set("Cache-Control", "no-store");
      return new Response(upstream.body, {
        status: upstream.status,
        statusText: upstream.statusText,
        headers,
      });
    } catch {
      return Response.json(
        {detail: "Layanan database publik sementara tidak dapat dijangkau."},
        {status: 502, headers: {"Cache-Control": "no-store"}},
      );
    }
  },
};
