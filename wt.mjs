import {valid} from '/Users/rick/workspace/limiting-factor/worker/index.js'
import fs from 'fs'
const t=fs.readFileSync('lf/share.json','utf8')
console.log(valid(t), ['{"john_smith":1}','{"prompts":"hello"}','{"wait_share":0.83}','{"prompts":3707}','{"sr_drain":"lt5"}','[1]','{}','{"prompts":1e999}'].map(valid).join(' '))
