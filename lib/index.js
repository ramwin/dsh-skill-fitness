/**
 * DSH skill bundle: register the `fitness-coach` skill into `ctx.skills`.
 *
 * The skill body, reference docs, templates and Python helper scripts live in
 * `skills/fitness-coach/` and ship inside the npm package. Registration resolves
 * `{{SKILL_DIR}}` to that absolute directory so commands written inside the skill
 * body are directly runnable on any machine that installs this package.
 *
 * @module dsh-skill-fitness
 */
import { existsSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

/** Cordis plugin name. */
export const name = 'skill-fitness-coach'

/** `ctx.skills` is the only host capability this plugin needs. */
export const inject = ['skills']

/** Absolute directory holding the skill body, references and scripts. */
export const SKILL_DIR = join(dirname(fileURLToPath(import.meta.url)), '..', 'skills', 'fitness-coach')

/** Skill id presented to the model and to human `/` commands. */
export const SKILL_NAME = 'fitness-coach'

/** Single-line routing description (kept identical to SKILL.md frontmatter). */
export const SKILL_DESCRIPTION =
  'AI 健身私教与力量训练排课/记录方法：48 h 恢复窗「今天能练什么」清单、动作中英+方向三件套、配重×组×次×RIR 双进阶处方、动作要点卡、纯事实 CSV 记录与周容量分析、口径防漂移检查、红黄绿肌肉群示意图。Use when the user asks for workout plans, strength training prescriptions, what muscle groups can train today, exercise form cues, gym machine selection, or logging/analyzing workout data (健身, 排训练, 今天练什么, 配重, 组数次数, 动作要领, 训练记录).'

/** Helper scripts referenced by the skill body; warned about if missing. */
export const SCRIPTS = [
  'training_analysis.py',
  'window_table.py',
  'check_consistency.py',
  'muscle_map.py',
]

/**
 * Strip a leading YAML frontmatter block, as the filesystem skill provider does.
 * @param {string} text - raw markdown file contents.
 * @returns {string} markdown body without the frontmatter fence.
 */
export function stripFrontmatter(text) {
  return text.replace(/^\uFEFF?---\r?\n[\s\S]*?\r?\n---\r?\n?/, '')
}

/**
 * Read the packaged skill body and resolve its resource placeholder.
 * @param {string} [dir] - skill directory override (tests).
 * @returns {{ name: string, description: string, content: string, source: string, resourceBase: { kind: 'directory', path: string } }}
 */
export function loadSkill(dir = SKILL_DIR) {
  const content = stripFrontmatter(readFileSync(join(dir, 'SKILL.md'), 'utf8')).replaceAll('{{SKILL_DIR}}', dir)
  return {
    name: SKILL_NAME,
    description: SKILL_DESCRIPTION,
    content,
    source: 'bundled',
    resourceBase: { kind: 'directory', path: dir },
  }
}

/**
 * Register the skill for the lifetime of this plugin fiber.
 * @param {import('@deepseek-ai/cordis').Context} ctx - host context carrying `skills`.
 */
export function apply(ctx) {
  const skill = loadSkill()
  for (const script of SCRIPTS) {
    const p = join(SKILL_DIR, 'scripts', script)
    if (!existsSync(p)) {
      ctx.logger?.warn?.(`fitness-coach skill: ${p} is missing from the installed package`)
    }
  }
  ctx.skills.register(skill)
}
