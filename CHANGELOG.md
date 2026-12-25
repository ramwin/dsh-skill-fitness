# Changelog

## 0.2.0

- 组式规则升级：在「换机快（插销改重）+ 场地空闲不抢占」条件下，新增默认「拮抗交错配对（paired sets）」规则——同一动作两组实际间隔 ≥2 min（多关节主项 2–3 min，轻量配件 ≥90 s），明确「交错 ≠ 不休息」。
- 明确 4 类仍用传统直组的场景（探档/新档首课、同机双功能切换、核心/腰稳定动作、拥挤慢换机）与禁止项（同肌群相似动作交错、几乎不歇的紧凑超级组）。
- 新增组式文献依据表（Zhang 2025 *Sports Medicine* meta、Iversen 2024 JSCR RCT、Singer 2024 Bayesian meta、Schoenfeld 2016 JSCR RCT，附 PubMed/PMC 链接）。
- 同步更新 `SKILL.md` 输出契约、`rules.md` §1/§6.2/§6.3/§7.2、速查模板 `默认组式` 占位项与 README 描述。

## 0.1.0

- 首个公开版本：注册 `fitness-coach` 技能（仅宿主 `ctx.skills`，无浏览器端）。
- 技能正文 + 三份专题参考（`rules.md` / `exercises.md` / `data.md`）+ 速查表模板。
- 自带 4 个零第三方依赖的 Python 脚本（均支持 `--self-test`）：
  - `window_table.py`：生成「今天能练什么」恢复窗清单（含配件、同肌群合并计窗、恢复信号分级与容差放行）；
  - `training_analysis.py`：把纯事实 CSV 汇总成周对账 / 肌群周容量 / 动作趋势 / 断档 / 恢复与数据缺口分析包；
  - `check_consistency.py`：按配置文件检查多文档间的配重漂移、窗口算术、动作覆盖、已作废口径回潮与器械盘点覆盖；
  - `muscle_map.py`：按肌群最近刺激时刻生成正/背面红黄绿人体肌肉群 SVG 图（中文 + English + 拼音，协同肌只黄不红）。
- 全包内容通用脱敏：不含任何个人身高体重、个人工作配重、住址/公司/场馆信息、个人域名或机器路径；附自动脱敏扫描测试。
