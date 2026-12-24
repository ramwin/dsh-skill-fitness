import { strict as assert } from 'node:assert'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')

function walk(dir) {
  const out = []
  for (const name of readdirSync(dir)) {
    if (name === '.git' || name === 'node_modules' || name === '__pycache__' || name.endsWith('.pyc')) continue
    const p = join(dir, name)
    const st = statSync(p)
    if (st.isDirectory()) out.push(...walk(p))
    else out.push(p)
  }
  return out
}

const FORBIDDEN = [
  { label: '个人用户名/家目录', re: /wangx|\/Users\/|\/home\/[a-z]/i },
  { label: '个人域名', re: /ramwin\.com|[a-z0-9-]+\.ramwin\./i },
  { label: '工作地点/园区', re: /练秋湖|华为|华为云/ },
  { label: '私人住处/家庭信息', re: /嘉定|出租屋|浦乐汇|徐吉人|西竹|小七/ },
  { label: '真实公网/内网 IP 段', re: /47\.100\.|116\.235\.|192\.168\.|10\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.|240[89a-f]:/i },
  { label: '私有部署端口/本机服务路径', re: /18008|127\.0\.0\.1:9\d{3}|\/tmp\/chrome-auto/ },
  { label: '个人体测基线', re: /167\s*cm|82\.0\s*kg|BMI\s*29|腰围\s*100/ },
  { label: '个人标志性工作配重组合', re: /52\s*\+\s*半档|实插\s*52|腿举\s*55\s*kg|腿弯举\s*41\s*kg|外展\s*36\s*kg|内收\s*27\s*kg|面拉\s*30\s*lb|帕洛夫推\s*35\s*lb/ },
  { label: '个人真实训练记录日期（示例统一用 2026-03 虚构日期）', re: /2026-1[12]-\d{2}/ },
  { label: 'life 仓私有目录耦合', re: /索引\/速查-健身\.md|健康\/训练记录\.csv|life\.ramwin/ },
]

test('entire repository content is free of personal, network, and private-life identifiers', () => {
  const files = walk(ROOT)
  assert.ok(files.length >= 15, `expected full skill bundle files, got ${files.length}`)
  const hits = []
  for (const f of files) {
    const rel = f.slice(ROOT.length + 1)
    if (rel === 'test/privacy.test.js') continue // 扫描器自身含规则字面量，跳过并做下方阳性对照
    const text = readFileSync(f, 'utf8')
    for (const rule of FORBIDDEN) {
      if (rule.re.test(text)) hits.push(`${rel}: matched ${rule.label} (${String(text.match(rule.re)[0])})`)
    }
  }
  assert.deepEqual(hits, [], `desensitization scan found leaks:\n${hits.join('\n')}`)
})

test('privacy scanner rules have positive controls (regexes actually catch their target)', () => {
  const samples = [
    '/Users/wangx/notes',
    'https://dsh.ramwin.com/',
    '练秋湖',
    '徐吉人',
    '192.168.1.20',
    '端口 18008',
    '167 cm',
    '腿举 55 kg',
    '2026-12-17',
    '索引/速查-健身.md',
  ]
  for (const s of samples) {
    assert.ok(FORBIDDEN.some((r) => r.re.test(s)), `scanner failed positive control on sample: ${s}`)
  }
})

test('skill files do not hardcode personal prescriptions as defaults', () => {
  const files = walk(join(ROOT, 'skills'))
  for (const f of files) {
    const text = readFileSync(f, 'utf8')
    // 卡片与模板中禁止「52 kg」「41 kg」「36 kg」等个人现档具体公斤数
    for (const w of [52, 41, 36]) {
      assert.ok(!new RegExp(`\\b${w}\\s*kg`).test(text), `${f} contains signature working load ${w} kg`)
    }
  }
})
