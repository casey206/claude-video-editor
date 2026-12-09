// scripts/to_tw.mjs — stdin 簡體/混雜中文 → stdout 台灣繁體（opencc-js s2twp）
// 用法： echo "视频剪辑" | node scripts/to_tw.mjs   （需 scripts/node_modules，setup.sh 會裝）
import { createRequire } from 'module'
import { fileURLToPath } from 'url'
import { dirname, join } from 'path'
const here = dirname(fileURLToPath(import.meta.url))
const require = createRequire(join(here, 'package.json'))
const OpenCC = require('opencc-js')
const conv = OpenCC.Converter({ from: 'cn', to: 'twp' })
let buf = ''
process.stdin.setEncoding('utf8')
process.stdin.on('data', (d) => (buf += d))
process.stdin.on('end', () => process.stdout.write(conv(buf)))
