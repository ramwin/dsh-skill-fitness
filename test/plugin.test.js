import { strict as assert } from 'node:assert'
import { existsSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

import {
  SCRIPTS, SKILL_DESCRIPTION, SKILL_DIR, SKILL_NAME, apply, loadSkill, stripFrontmatter,
} from '../lib/index.js'

const PKG_ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')

function parseFrontmatter(text) {
  const m = text.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n/)
  assert.ok(m, 'SKILL.md must have YAML frontmatter')
  const out = {}
  for (const line of m[1].split(/\r?\n/)) {
    const idx = line.indexOf(':')
    if (idx > 0) {
      const key = line.slice(0, idx).trim()
      let val = line.slice(idx + 1).trim()
      if (val.startsWith('"') && val.endsWith('"')) val = JSON.parse(val)
      out[key] = val
    }
  }
  return out
}

test('stripFrontmatter strips leading YAML block only (incl. BOM)', () => {
  assert.equal(stripFrontmatter('---\nname: x\n---\n\n# body\n'), '\n# body\n')
  assert.equal(stripFrontmatter('﻿---\nname: x\n---\n# body\n'), '# body\n')
  assert.equal(stripFrontmatter('# no frontmatter\n'), '# no frontmatter\n')
})

test('loadSkill resolves {{SKILL_DIR}} and returns a valid DSH skill contract', () => {
  const skill = loadSkill()
  assert.equal(skill.name, SKILL_NAME)
  assert.equal(skill.description, SKILL_DESCRIPTION)
  assert.ok(!skill.content.includes('{{'), 'unresolved placeholder left in content')
  assert.ok(skill.content.includes(SKILL_DIR), 'absolute skill directory not injected')
  assert.ok(!skill.content.startsWith('---'), 'frontmatter leaked into content')
  assert.deepEqual(skill.resourceBase, { kind: 'directory', path: SKILL_DIR })
})

test('SKILL.md frontmatter name/description match lib/index.js registration metadata', () => {
  const fm = parseFrontmatter(readFileSync(join(SKILL_DIR, 'SKILL.md'), 'utf8'))
  assert.equal(fm.name, SKILL_NAME)
  assert.equal(fm.description, SKILL_DESCRIPTION)
})

test('referenced references, templates and scripts all exist in package', () => {
  for (const rel of [
    'references/rules.md',
    'references/exercises.md',
    'references/data.md',
    'templates/quickref-template.md',
    'templates/plan.example.json',
    ...SCRIPTS.map((s) => `scripts/${s}`),
  ]) {
    assert.ok(existsSync(join(SKILL_DIR, rel)), `missing packaged resource: ${rel}`)
  }
  const body = loadSkill().content
  const scriptsDir = join(SKILL_DIR, 'scripts')
  assert.ok(body.includes(scriptsDir), 'SKILL.md should point at resolved scripts directory')
  for (const s of SCRIPTS) {
    assert.ok(body.includes(`$S/${s}`), `SKILL.md command block should invoke $S/${s}`)
  }
})

test('section cross-references in SKILL.md match actual headings in reference files', () => {
  const rules = readFileSync(join(SKILL_DIR, 'references', 'rules.md'), 'utf8')
  for (let n = 1; n <= 9; n++) {
    assert.ok(new RegExp(`^## ${n}\\. `, 'm').test(rules), `rules.md missing ## ${n}. heading`)
  }
  const data = readFileSync(join(SKILL_DIR, 'references', 'data.md'), 'utf8')
  for (const n of [2, 3, 5, 6, 7, 8]) {
    assert.ok(new RegExp(`^## ${n}\\. `, 'm').test(data), `data.md missing ## ${n}. heading`)
  }
})

test('apply registers exactly one skill and warns on nothing when files exist', () => {
  const registered = []
  const warnings = []
  const ctx = {
    skills: { register: (s) => registered.push(s) },
    logger: { warn: (w) => warnings.push(w) },
  }
  apply(ctx)
  assert.equal(registered.length, 1)
  assert.equal(registered[0].name, 'fitness-coach')
  assert.deepEqual(warnings, [])
})

test('bundle manifest, cordis patch and publish metadata are complete and safe', () => {
  const pkg = JSON.parse(readFileSync(join(PKG_ROOT, 'package.json'), 'utf8'))
  assert.equal(pkg.name, 'dsh-skill-fitness')
  assert.ok(!pkg.private, 'package must not be private')
  assert.ok(pkg.dsh && pkg.dsh.bundle && pkg.dsh.bundle.patch === './cordis.patch.yml')
  assert.ok(existsSync(join(PKG_ROOT, pkg.dsh.bundle.patch)))
  const patch = readFileSync(join(PKG_ROOT, 'cordis.patch.yml'), 'utf8')
  assert.ok(patch.includes('skill-fitness-coach') && patch.includes('dsh-skill-fitness'))
  assert.ok(!pkg.peerDependencies, 'no @deepseek-ai peerDependencies so prerelease semver gate cannot skip bundle')
  assert.ok(pkg.keywords.includes('dsh-plugin'))
  // Ensure entry file is tracked under files and lib negation exists in .gitignore
  const gitignore = readFileSync(join(PKG_ROOT, '.gitignore'), 'utf8')
  assert.ok(gitignore.includes('!lib/'), '.gitignore must re-include lib/ against global ignores')
})
