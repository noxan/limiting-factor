// Stores each submitted share.json in KV. Read them with ./pull.sh
// Same rules as validate() in measure.py. schema.json is generated: python3 measure.py schema > worker/schema.json
import schema from './schema.json'

const keys = new Set(schema.keys), counts = new Set(schema.counts)
const cors = { 'access-control-allow-origin': '*' }

export function valid(text) {
  let d
  try { d = JSON.parse(text) } catch { return false }
  if (!d || typeof d !== 'object' || Array.isArray(d) || !Object.keys(d).length) return false
  return Object.entries(d).every(([k, v]) => {
    if (!keys.has(k)) return false
    if (v === null) return true
    if (typeof v === 'string') return k in schema.choices ? schema.choices[k].includes(v) : v === 'lt5' && counts.has(k)
    if (typeof v !== 'number' || !Number.isFinite(v) || v < 0 || v > 1e7 || k in schema.choices) return false
    if (k.endsWith('_share')) return v <= 1 && Math.abs(v * 20 - Math.round(v * 20)) < 1e-9
    return Number(v.toPrecision(2)) === v
  })
}

export default {
  async fetch(req, env) {
    if (req.method !== 'POST') return new Response('POST only', { status: 405, headers: cors })
    const text = await req.text()
    // ponytail: schema check and size cap are the only abuse guards; add sign-in if fake data shows up
    if (text.length > 20000 || !valid(text)) return new Response('rejected: not a valid share.json', { status: 400, headers: cors })
    // key: date only plus a random id, so the exact time of a submission is not kept
    await env.RESULTS.put(`${new Date().toISOString().slice(0, 10)}-${crypto.randomUUID()}`, text)
    return new Response('ok', { headers: cors })
  },
}
