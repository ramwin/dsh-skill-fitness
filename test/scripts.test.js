import { strict as assert } from 'node:assert'
import { spawnSync } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'

import { SCRIPTS, SKILL_DIR } from '../lib/index.js'

const SCRIPTS_DIR = join(SKILL_DIR, 'scripts')

function runPy(args, opts = {}) {
  const r = spawnSync('python3', args, { encoding: 'utf-8', ...opts })
  if (r.error) throw r.error
  return r
}

test('all four bundled Python scripts pass --self-test', () => {
  for (const script of SCRIPTS) {
    const p = join(SCRIPTS_DIR, script)
    assert.ok(existsSync(p), `${script} missing`)
    const r = runPy([p, '--self-test'])
    assert.equal(r.status, 0, `${script} --self-test failed:\nSTDOUT:\n${r.stdout}\nSTDERR:\n${r.stderr}`)
    assert.ok(r.stdout.includes('self-test ok'), `${script} did not print self-test ok: ${r.stdout}`)
  }
})

test('CLI smoke tests on example files produce usable outputs in temp dir', () => {
  const tmp = mkdtempSync(join(tmpdir(), 'dsh-fitness-test-'))
  try {
    // window_table from shipped plan.example.json
    const planPath = join(SKILL_DIR, 'templates', 'plan.example.json')
    const w = runPy([join(SCRIPTS_DIR, 'window_table.py'), '--plan', planPath, '--now', '2026-03-02T12:00', '--format', 'json'])
    assert.equal(w.status, 0, w.stderr)
    const parsed = JSON.parse(w.stdout)
    assert.equal(parsed.rows.length, 5)
    assert.ok(parsed.rows.some((r) => r.name === '外展'), 'accessory exercise must be present')

    // training_analysis init + analyze empty CSV
    const dataDir = join(tmp, 'fitness-data')
    const init = runPy([join(SCRIPTS_DIR, 'training_analysis.py'), '--init', '--dir', dataDir])
    assert.equal(init.status, 0, init.stderr)
    const ana = runPy([
      join(SCRIPTS_DIR, 'training_analysis.py'),
      '--csv', join(dataDir, '训练记录.csv'),
      '--body-csv', join(dataDir, '身体读数.csv'),
      '--md',
    ])
    assert.equal(ana.status, 0, ana.stderr)
    assert.ok(ana.stdout.includes('训练记录分析包'))

    // check_consistency init-config produces valid JSON
    const cfgPath = join(tmp, 'fitness-facts.json')
    const cc = runPy([join(SCRIPTS_DIR, 'check_consistency.py'), '--init-config', cfgPath])
    assert.equal(cc.status, 0, cc.stderr)
    const cfg = JSON.parse(readFileSync(cfgPath, 'utf8'))
    assert.ok(cfg.loads && cfg.window_hours === 48)

    // muscle_map init-state + render SVG
    const stPath = join(tmp, 'muscle-state.json')
    const ms = runPy([join(SCRIPTS_DIR, 'muscle_map.py'), '--init-state', stPath])
    assert.equal(ms.status, 0, ms.stderr)
    const outDir = join(tmp, 'svg-out')
    const mm = runPy([
      join(SCRIPTS_DIR, 'muscle_map.py'),
      '--state', stPath,
      '--now', '2026-03-02T12:00',
      '--out-dir', outDir,
    ])
    assert.equal(mm.status, 0, mm.stderr)
    assert.ok(existsSync(join(outDir, '肌肉群示意图-正面.svg')))
    assert.ok(existsSync(join(outDir, '肌肉群示意图-背面.svg')))
  } finally {
    rmSync(tmp, { recursive: true, force: true })
  }
})
