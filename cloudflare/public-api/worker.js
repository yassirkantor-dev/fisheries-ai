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
    if (!ALLOWED_PATHS.some(route =>
      route.method === request.method && route.pattern.test(incoming.pathname)
    )) {
      return Response.json({detail: "Rute API publik tidak ditemukan."}, {status: 404});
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
