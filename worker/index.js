// Stores each submitted share.json in KV, one entry per random id (a later upload replaces the earlier one).
// Same rules as validate() in measure.py. schema.json is generated: python3 measure.py schema > worker/schema.json
import schema from './schema.json'

const keys = new Set(schema.keys), counts = new Set(schema.counts)
const cors = { 'access-control-allow-origin': '*' }

export function parse(text) {
  let d
  try { d = JSON.parse(text) } catch { return null }
  if (!d || typeof d !== 'object' || Array.isArray(d) || !/^[0-9a-f]{16}$/.test(d.sid)) return null
  const ok = Object.entries(d).every(([k, v]) => {
    if (!keys.has(k)) return false
    if (v === null || k === 'sid') return true
    if (typeof v === 'string') return k in schema.choices ? schema.choices[k].includes(v) : v === 'lt5' && counts.has(k)
    if (typeof v !== 'number' || !Number.isFinite(v) || v < 0 || v > 1e7 || k in schema.choices) return false
    if (k.endsWith('_share')) return v <= 1 && Math.abs(v * 20 - Math.round(v * 20)) < 1e-9
    return Number(v.toPrecision(2)) === v
  })
  return ok ? d : null
}

export default {
  async fetch(req, env) {
    if (req.method !== 'POST') return new Response('POST only', { status: 405, headers: cors })
    const text = await req.text()
    // ponytail: schema check and size cap are the only abuse guards; add sign-in if fake data shows up
    const d = text.length <= 20000 && parse(text)
    if (!d) return new Response('rejected: not a valid share.json', { status: 400, headers: cors })
    // only the day is kept, not the time of a submission
    await env.RESULTS.put(d.sid, text, { metadata: { day: new Date().toISOString().slice(0, 10) } })
    return new Response('ok', { headers: cors })
  },
}
