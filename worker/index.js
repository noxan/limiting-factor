// Stores each submitted share.md in KV. Read: wrangler kv key list/get --binding RESULTS --remote
const cors = { 'access-control-allow-origin': '*' }
export default {
  async fetch(req, env) {
    if (req.method !== 'POST') return new Response('POST only', { status: 405, headers: cors })
    const text = await req.text()
    // ponytail: size cap is the only abuse guard; add Turnstile if spam shows up
    if (!text.trim() || text.length > 20000) return new Response('empty or too long', { status: 400, headers: cors })
    await env.RESULTS.put(`${new Date().toISOString()}-${crypto.randomUUID().slice(0, 8)}`, text)
    return new Response('ok', { headers: cors })
  },
}
