# dsh-skill-fitness

[![npm](https://img.shields.io/npm/v/dsh-skill-fitness?logo=npm&color=cb3837)](https://www.npmjs.com/package/dsh-skill-fitness)
[![license](https://img.shields.io/npm/l/dsh-skill-fitness?color=blue)](LICENSE)
[![dsh-plugin](https://img.shields.io/badge/DSH-skill%20bundle-4d6bfe)](https://github.com/topics/dsh-plugin)

> 给 DeepSeek Harness 装一个 **`fitness-coach`** 技能：一套在真实「健身小白 + 忙碌上班族」场景里磨出来的
> AI 私教方法论与工具脚本——把「今天练什么、多重、做几组、动作怎么做、练完怎么记、文档有没有写乱」
> 从每次临场发挥，变成有清单、有判据、有脚本的闭环。
>
> A DSH skill bundle that turns an LLM into a disciplined strength-training coach:
> 48 h muscle-window gating with recovery-signal overrides, unambiguous exercise names
> (Chinese + English + direction), double progression with RIR caps, form-cue cards,
> fact-only CSV logging and analysis, cross-document consistency checks, and a red/yellow/green muscle map.

**全包零个人数据**：不含任何真实用户的身高体重、工作配重、住址、公司、场馆、域名或机器路径。
所有配重模板都是占位符或通用示例值，装上后由 AI 按**你自己的**器械与读数建档。

---

## 这个技能解决什么痛点

1. **动作认错机器**：「腿弯举」被理解成腿向上抬，结果在腿屈伸机上练了股四头、腘绳肌白欠两天。
   → 本技能强制**中文 + English + 方向**三件套（如 `坐姿腿弯举 Leg Curl（脚跟往臀勾）`），并区分一机双功能读数。
2. **排课漏配件、把 48 h 卡成铁律**：只排主项忘掉外展/核心；或者差 40 分钟就死活不排。
   → 先跑**「今天能练什么」窗表**（主项配件一视同仁），48 h 是刻度、差 ±2–4 h 按恢复信号放行；
   真正的停练判据是三条恢复信号（次数掉 >10% / 酸紧影响幅度 / 关节单侧放射痛）。
3. **「练一下腿」式空话**：没有时间、没有配重、没有组次、没有 RIR。
   → 输出契约强制写满 `配重 | 组数×次数 | RIR | 组间休息 | 升降档触发条件`，并附组序与组间规则（拮抗交错配对 vs 直组，附文献依据）。
4. **记录混着观点、计划当事实**：没报的动作被当成「可能做了」；CSV 里写「偏重、下次加档」。
   → **纯事实 CSV**（只记报的数、没报留空、`warmup=1` 不计容量）＋ **速查档位层**（唯一事实源）＋ **台账判读层** 三权分立；
   **没报 = 没做，不追问**。
5. **同一配重写在五处、改一处漏四处**：口径漂移反复出现。
   → `check_consistency.py` 按配置文件自动查配重漂移、48 h 窗算术、动作覆盖、作废口径回潮、器械盘点覆盖。
6. **看不清哪些肌群能练**：
   → `muscle_map.py` 一键生成正/背面红黄绿人体肌肉群 SVG（中文 + English + 拼音，协同肌只黄不红，图上不写死配重）。

## 安装

### 方式一：作为 DSH 插件安装（推荐）

```bash
# 发布 24 小时内请带精确版本号（pnpm 默认 minimumReleaseAge 会跳过 24 h 内的新版本）：
dsh plugin --profile web add dsh-skill-fitness@0.2.0

# 发布满 24 小时后也可以直接：
dsh plugin --profile web add dsh-skill-fitness
```

如果你的 npm/pnpm 默认走镜像且镜像尚未同步，可显式指定官方源：

```bash
dsh plugin --profile web add dsh-skill-fitness@0.2.0 --registry https://registry.npmjs.org
```

也可以在 Web 界面 **Plugins → Add plugin** 里填 `dsh-skill-fitness@0.2.0` 安装。

**装完重启一次 `dsh web`**（这是纯宿主技能包，启动时通过 `ctx.skills.register` 注册技能），
之后新会话即可在技能目录看到 `fitness-coach`。若你的 profile 不叫 `web`，把 `--profile` 换成对应名字。

### 方式二：只拷贝技能目录（不装插件）

```bash
git clone https://github.com/ramwin/dsh-skill-fitness.git
cp -R dsh-skill-fitness/skills/fitness-coach ~/.dsh/skills/fitness-coach
```

## 触发方式

模型可按描述自动路由，也可以直接点名 `/fitness-coach`：

- 「帮我排今天 20 分钟的力量训练」「明天中午练什么」
- 「腿弯举和腿屈伸有什么区别？给我讲讲动作要领」
- 「记一下：今天坐姿推胸 30 kg 做了 2 组 10/9，末次还能做 2 个」
- 「最近是不是练少了？帮我分析一下训练记录」
- 「更新一下肌肉群示意图 / 看看今天哪些肌群能练」
- 「检查一下我这几篇健身文档配重和窗口有没有写矛盾」

## 自带脚本（不装 DSH 也能单独用）

四个脚本只用 Python 标准库（Python ≥3.9），都可先跑 `--self-test` 自检。
假设已解压或克隆本仓库：

```bash
S=skills/fitness-coach/scripts

# 0. 自检（不需要任何输入文件）
python3 "$S/window_table.py" --self-test
python3 "$S/training_analysis.py" --self-test
python3 "$S/check_consistency.py" --self-test
python3 "$S/muscle_map.py" --self-test

# 1. 生成「今天能练什么」恢复窗清单（配件与主项一视同仁）
python3 "$S/window_table.py" --plan skills/fitness-coach/templates/plan.example.json --now 2026-03-02T12:00

# 2. 初始化纯事实 CSV 模板并做训练分析
python3 "$S/training_analysis.py" --init --dir ./fitness-data
python3 "$S/training_analysis.py" --csv ./fitness-data/训练记录.csv \
  --body-csv ./fitness-data/身体读数.csv --md

# 3. 跨文档口径一致性检查（配重 / 48h 窗算术 / 覆盖 / 作废口径 / 器械盘点）
python3 "$S/check_consistency.py" --init-config ./fitness-facts.json
python3 "$S/check_consistency.py" --config ./fitness-facts.json --root .

# 4. 生成正/背面红黄绿肌肉群 SVG 图（再按 README 用浏览器或 headless Chrome 导 PNG）
python3 "$S/muscle_map.py" --init-state ./muscle-state.json
python3 "$S/muscle_map.py" --state ./muscle-state.json --out-dir ./out
```

SVG 转 2 倍 PNG（macOS 示例，其他系统把浏览器二进制换成 `google-chrome` / `chromium`）：

```bash
BROWSER_BIN="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
"$BROWSER_BIN" --headless=new --disable-gpu --hide-scrollbars \
  --force-device-scale-factor=2 --window-size=860,700 \
  --screenshot="./out/肌肉群示意图-正面.png" "file://$PWD/out/肌肉群示意图-正面.svg"
```

## 目录结构

```text
lib/index.js                                  # ctx.skills.register 入口（解析 {{SKILL_DIR}}）
cordis.patch.yml                              # DSH bundle patch
skills/fitness-coach/
  SKILL.md                                    # 技能主入口：8 条总原则、5 类场景分流、排课输出契约
  references/
    rules.md                                  # 排课、48h 窗与恢复信号、双进阶、配对与组序、新器械进池、保底槽、有氧减脂
    exercises.md                              # 动作三件套对照表、同机多工位警示、14 张通用动作要点卡、有氧器械
    data.md                                   # CSV schema、三层边界、单位换算、唯一事实源矩阵、口径治理纪律
  templates/
    quickref-template.md                      # 可直接建在自己的笔记仓里的「速查-健身」模板
  scripts/
    window_table.py
    training_analysis.py
    check_consistency.py
    muscle_map.py
test/                                         # node --test：插件契约、脱敏扫描、脚本自测、打包文件完整性
```

## 开发

```bash
npm test
```

## 安全与免责说明

本技能提供力量训练的组织、排课与动作教学方法，**不构成医疗或康复诊断**。
关节痛、单侧不对称痛、放射痛或麻木、胸闷头晕心慌等情况应立即停练并就医。
`rules.md` 中标注为「建议值 / 经验参考」的数字是可调整的默认值，不是个体硬性标准。

## License

MIT
