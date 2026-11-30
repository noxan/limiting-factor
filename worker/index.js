// Limiting Factor collector. GET: the upload format, for agents and people. POST: store one submission.
// Forgiving: accepts share.json as made by measure.py, JSON in another shape, or JSON inside Markdown.
// Unknown keys are dropped, numbers are coarsened, answers are capped. Nothing is published one by one.
// schema.json is generated: python3 measure.py schema > worker/schema.json
import schema from './schema.json'

const numeric = new Set(schema.keys.filter(k => !schema.text.includes(k) && k !== 'sid'))
const counts = new Set(schema.counts)
const text = new Set(schema.text)
const cors = { 'access-control-allow-origin': '*', 'content-type': 'text/plain; charset=utf-8' }

const SPEC = `Limiting Factor: upload format
==============================

POST the file lf/share.json, written by \`python3 measure.py finish\`, unedited:

  curl -sS -X POST --data-binary @lf/share.json ${'$URL'}

Body: one flat JSON object. Content type does not matter.
- "sid": 16 hex characters from lf/sid. A later upload with the same sid replaces the earlier one.
- Numbers: the keys measure.py computes, e.g. "wait_share": 0.85, "turn_seconds_median": 29.0.
  Shares are rounded to 0.05, other numbers to 2 significant digits, counts under 5 are "lt5".
- Answers: "a_<question>": the person's own words, at most ${schema.maxlen} characters each. "" means skipped.

Questions (a_<key>):
${Object.entries(schema.questions).map(([k, q]) => `  a_${k}: ${q}`).join('\n')}

Number keys:
  ${[...numeric].join(', ')}

Reply: first line "ok" when stored, then what was kept and dropped. Anything else: not stored.
Never send transcripts, metrics.json, sample.jsonl or report.html.
`

function extract(body) {
  for (const t of [body, (body.match(/```(?:json)?\s*([\s\S]*?)```/) || [])[1], body.slice(body.indexOf('{'), body.lastIndexOf('}') + 1)]) {
    try { const d = JSON.parse(t); if (d && typeof d === 'object' && !Array.isArray(d)) return d } catch {}
  }
  return null
}

export function clean(d) {
  const flat = {}
  for (const [k, v] of Object.entries(d)) {
    if (v && typeof v === 'object' && !Array.isArray(v)) Object.assign(flat, v)  // e.g. {"metrics": {...}, "answers": {...}}
    else flat[k] = v
  }
  const out = {}, dropped = []
  for (let [k, v] of Object.entries(flat)) {
    if (!text.has(k) && text.has('a_' + k)) k = 'a_' + k
    if (k === 'sid' && typeof v === 'string' && /^[0-9a-f]{16}$/.test(v)) out.sid = v
    else if (text.has(k) && (typeof v === 'string' || typeof v === 'number')) out[k] = String(v).slice(0, schema.maxlen)
    else if (numeric.has(k) && v === null) out[k] = null
    else if (numeric.has(k) && v === 'lt5' && counts.has(k)) out[k] = v
    else if (numeric.has(k) && Number.isFinite(Number(v)) && v !== '' && typeof v !== 'boolean') {
      let n = Math.min(Math.max(Number(v), 0), 1e7)
      if (k.endsWith('_share')) n = Math.round(Math.min(n, 1) * 20) / 20
      else if (counts.has(k) && n > 0 && n < 5) n = 'lt5'
      else n = Number(n.toPrecision(2))
      out[k] = n
    } else dropped.push(String(k).slice(0, 40))
  }
  return { out, dropped }
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url).origin
    if (req.method !== 'POST') return new Response(SPEC.replace('$URL', url), { headers: cors })
    const body = await req.text()
    if (body.length > 100000) return new Response(`too large: send lf/share.json only. Format: GET ${url}\n`, { status: 413, headers: cors })
    const d = extract(body)
    const { out, dropped } = d ? clean(d) : { out: {}, dropped: [] }
    const nums = Object.keys(out).filter(k => numeric.has(k)).length, answers = Object.keys(out).filter(k => text.has(k)).length
    if (!nums && !answers) {
      // older prompts produced a Markdown summary (share.md): keep it as text rather than lose it
      if (body.trim().length < 20) return new Response(`not stored: empty. Format: GET ${url}\n`, { status: 400, headers: cors })
      const sid = [...crypto.getRandomValues(new Uint8Array(8))].map(b => b.toString(16).padStart(2, '0')).join('')
      await env.RESULTS.put(sid, JSON.stringify({ sid, raw: body.slice(0, 20000) }), { metadata: { day: new Date().toISOString().slice(0, 10), raw: true } })
      return new Response(`ok\nstored as text under id ${sid}. Thank you. (The current format is JSON: GET ${url})\n`, { headers: cors })
    }
    out.sid ||= [...crypto.getRandomValues(new Uint8Array(8))].map(b => b.toString(16).padStart(2, '0')).join('')
    // only the day is kept, not the time of a submission
    await env.RESULTS.put(out.sid, JSON.stringify(out), { metadata: { day: new Date().toISOString().slice(0, 10) } })
    return new Response(`ok\nstored ${nums} numbers and ${answers} answers under id ${out.sid}` +
      (dropped.length ? `\ndropped unknown keys: ${dropped.join(', ')}` : '') + '\n', { headers: cors })
  },
}
