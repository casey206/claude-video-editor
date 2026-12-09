// tools/to_tw.mjs — stdin 簡體/混雜中文 → stdout 台灣繁體（opencc-js s2twp）
// 用法： echo "视频剪辑" | node tools/to_tw.mjs   （需 app/node_modules）
import { createRequire } from 'module'
import { fileURLToPath } from 'url'
import { dirname, join } from 'path'
const here = dirname(fileURLToPath(import.meta.url))
const require = createRequire(join(here, '..', 'app', 'package.json'))
const OpenCC = require('opencc-js')
// --chars 只轉字（s2t）；預設 twp 會連台灣用詞一起換（實例化→例項化）。
// 判斷「有沒有簡體字」要用 --chars，不然用詞差異會被誤判成簡體。
const conv = OpenCC.Converter({ from: 'cn', to: process.argv.includes('--chars') ? 'tw' : 'twp' })
let buf = ''
process.stdin.setEncoding('utf8')
process.stdin.on('data', (d) => (buf += d))
process.stdin.on('end', () => process.stdout.write(conv(buf)))
