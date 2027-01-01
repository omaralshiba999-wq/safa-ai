// Static-demo Worker. With Wrangler, the [assets] directory in
// wrangler.toml serves ../../site. This fetch handler is a safe fallback
// for health checks and unknown routes.
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/health") {
      return Response.json({ status: "ok", service: "safa-ai-demo", version: "2.0.0" });
    }
    if (env.ASSETS) {
      return env.ASSETS.fetch(request);
    }
    return new Response("Safa AI demo assets are not bound.", { status: 503 });
  },
};
