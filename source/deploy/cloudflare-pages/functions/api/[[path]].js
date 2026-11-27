// Cloudflare Pages Function: proxy /api/* của <project>.pages.dev về origin (API DocQA).
// Web tĩnh được Pages phục vụ trực tiếp từ edge; chỉ request API mới đi về origin.
// ORIGIN_URL, ORIGIN_SECRET cấu hình dạng secret của Pages project (deploy.sh pages).

const HOP_BY_HOP_HEADERS = ['connection', 'keep-alive', 'transfer-encoding', 'upgrade', 'host'];

export async function onRequest({ request, env }) {
  if (!env.ORIGIN_URL || !env.ORIGIN_SECRET) {
    return new Response('Proxy chưa được cấu hình', { status: 500 });
  }
  const incoming = new URL(request.url);
  const target = new URL(incoming.pathname + incoming.search, env.ORIGIN_URL);

  const headers = new Headers(request.headers);
  HOP_BY_HOP_HEADERS.forEach((name) => headers.delete(name));
  // Header bí mật: origin từ chối mọi request không đi qua Cloudflare
  headers.set('X-Origin-Auth', env.ORIGIN_SECRET);
  headers.set('X-Forwarded-Host', incoming.host);

  const hasBody = !['GET', 'HEAD'].includes(request.method);
  try {
    const response = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? request.body : undefined,
      redirect: 'manual',
    });
    // Trả nguyên body dạng stream -> câu trả lời NDJSON được đẩy dần về trình duyệt
    const result = new Response(response.body, response);
    result.headers.set('Cache-Control', 'no-store');
    return result;
  } catch (error) {
    return Response.json({ detail: `Máy chủ API không phản hồi: ${error.message}` }, { status: 502 });
  }
}
