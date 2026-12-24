#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨文档健身口径一致性检查器（配置文件驱动，零个人硬编码）。

为什么需要它：同一个当前配重/窗口/组数一旦同时写进「速查表、周计划、要点卡、排期表」多处，
改读数时漏改一处，AI 下次就会从另一处抄出旧重量。把唯一事实源写进 fitness-facts.json，
本脚本自动抓漂移、窗口算术错、动作漏行、已作废口径回潮、暂停期误排、盘点漏项。

用法：
    python3 check_consistency.py --init-config ./fitness-facts.json
    python3 check_consistency.py --config ./fitness-facts.json --root .
    python3 check_consistency.py --self-test

退出码：0 全部通过 / 1 发现口径不一致 / 2 配置或文件读取错误。
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import re
import sys
import tempfile
from pathlib import Path

DEFAULT_SKIP_WORDS = ["作废", "旧口径", "历史", "曾", "误记", "已改", "示例", "例：", "以前"]
DEFAULT_ALLOW_WORDS = ["作废", "旧口径", "已取消", "更正", "历史", "当时", "不再"]

EXAMPLE_CONFIG = {
    "window_hours": 48,
    "year": 2026,
    "window_doc": "速查-健身.md",
    "window_heading": "## 〇",
    "window_next_heading": "## 一",
    "docs": ["速查-健身.md", "训练动作要点卡.md", "周训练计划.md"],
    "loads": {
        "推胸": {"current": 20, "forbidden": [15]},
        "下拉": {"current": 30, "forbidden": []},
        "内收": {"current": 20, "forbidden": [30]},
    },
    "required_in_window": ["推胸", "下拉", "内收"],
    "dose": {},
    "dose_docs": ["周训练计划.md"],
    "legacy_forbidden": ["自重一律归家", "无档可降"],
    "skip_words": DEFAULT_SKIP_WORDS,
    "allow_words": DEFAULT_ALLOW_WORDS,
    "pause_rules": [
        {
            "when_text": "腰感未退",
            "exercise": "反向卷腹",
            "allow": ["暂停", "停", "不排", "不做", "砍", "跳过", "腰感退"],
        }
    ],
    "inventory_doc": "器械盘点.md",
    "inventory_heading": "## 一",
    "inventory_next_heading": "## 二",
    "inventory_required": ["推胸", "下拉"],
}


def body_without_changelog(text: str) -> str:
    i = text.find("\n## 版本记录")
    return text if i < 0 else text[:i]


def section_slice(text: str, start_sub: str | None, end_sub: str | None) -> tuple[str, bool]:
    if not start_sub:
        return text, True
    i = text.find(start_sub)
    if i < 0:
        return "", False
    j = len(text)
    if end_sub:
        j_pos = text.find(end_sub, i + len(start_sub))
        if j_pos >= 0:
            j = j_pos
    return text[i:j], True


def lineno(text: str, idx: int) -> int:
    return text.count("\n", 0, idx) + 1


def numbered_lines(text: str) -> list[tuple[int, str]]:
    return [(n + 1, ln) for n, ln in enumerate(text.splitlines())]


# 支持 "MM-DD HH:MM" / "MM-DD HH:M5"（5 表示个位分钟模糊）/ "YYYY-MM-DD HH:MM"
DT_RE = re.compile(r"(?:(\d{4})-)?(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d)([\dxX])")


def parse_dt_tuple(m: re.Match, default_year: int):
    yr = int(m.group(1)) if m.group(1) else default_year
    mm, dd, hh, mt, mo = int(m.group(2)), int(m.group(3)), int(m.group(4)), m.group(5), m.group(6)
    return (yr, mm, dd, hh, mt, mo)


def run_checks(cfg: dict, root: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warns: list[str] = []

    cache: dict[str, str] = {}

    def read_rel(rel: str) -> str:
        if rel not in cache:
            p = (root / rel) if not Path(rel).is_absolute() else Path(rel)
            if not p.is_file():
                raise FileNotFoundError(f"配置引用的文件不存在：{rel}（解析为 {p}）")
            cache[rel] = p.read_text(encoding="utf-8")
        return cache[rel]

    window_hours = int(cfg.get("window_hours", 48))
    default_year = int(cfg.get("year") or dt.date.today().year)
    skip_words = cfg.get("skip_words", DEFAULT_SKIP_WORDS)
    allow_words = cfg.get("allow_words", DEFAULT_ALLOW_WORDS)

    win_doc = cfg.get("window_doc")
    win_sec = ""
    if win_doc:
        w_text = read_rel(win_doc)
        sec, found = section_slice(w_text, cfg.get("window_heading", "## 〇"), cfg.get("window_next_heading", "## 一"))
        if not found:
            errors.append(f"{win_doc} 找不到窗口小节标题「{cfg.get('window_heading', '## 〇')}」")
        else:
            win_sec = body_without_changelog(sec)

    docs = cfg.get("docs") or ([win_doc] if win_doc else [])
    loads_raw = cfg.get("loads") or {}
    loads: dict[str, tuple[float | int, list]] = {}
    for act, val in loads_raw.items():
        if isinstance(val, dict):
            loads[act] = (val.get("current"), list(val.get("forbidden") or []))
        else:
            loads[act] = (val, [])

    # 1. 配重漂移（跳过版本记录与带历史/示例标记的行）
    for rel in docs:
        text = body_without_changelog(read_rel(rel))
        for n, ln in numbered_lines(text):
            if any(w in ln for w in skip_words):
                continue
            for act, (_cur, bad_list) in loads.items():
                if act not in ln or not bad_list:
                    continue
                for w in bad_list:
                    if re.search(r"%s[^|\n]{0,12}?%s\s*kg" % (re.escape(act), re.escape(str(w))), ln):
                        errors.append(f"{rel}:{n} 配重漂移：{act} 当前口径为 {_cur} kg，此处出现 {w} kg → {ln.strip()[:100]}")

    # 2. 48 h 窗算术 + 动作覆盖
    if win_doc and win_sec:
        for n, ln in numbered_lines(win_sec):
            if not ln.strip().startswith("|") or "---" in ln:
                continue
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if len(cells) < 3:
                continue
            act, last, until = cells[0], cells[1], cells[2]
            if "上次" in last and not DT_RE.search(last):
                continue  # 表头
            if "同肌群" in until or "已过" in until or until in ("—", "-", "已开"):
                continue
            ma = DT_RE.search(last)
            found_u = list(DT_RE.finditer(until))
            if not ma or not found_u:
                if re.search(r"\d{1,2}-\d{1,2}", last):
                    warns.append(f"{win_doc} 窗表「{act[:14]}」缺少可解析的时刻（需 MM-DD HH:MM），跳过算术验算")
                continue
            a = parse_dt_tuple(ma, default_year)
            um = found_u[-1]
            b = parse_dt_tuple(um, default_year)
            try:
                da = dt.datetime(a[0], a[1], a[2], a[3], int(a[4]) * 10)
                # 分钟个位是 x 时按 0 算参与小时对齐；先把分钟到十位对齐比
                ub_min = int(b[4]) * 10
                # 以「十分钟精度」比较：until 应等于 last + window_hours
                a_min_total = da.toordinal() * 1440 + da.hour * 60 + int(a[4]) * 10
                b_approx = dt.datetime(b[0], b[1], b[2], b[3], ub_min)
                b_min_total = b_approx.toordinal() * 1440 + b_approx.hour * 60 + ub_min
            except ValueError as e:
                errors.append(f"{win_doc} 窗表「{act[:14]}」日期无效：{e}")
                continue
            if abs((b_min_total - a_min_total) - window_hours * 60) > 0.01:
                errors.append(
                    f"{win_doc} 窗表「{act[:14]}」不是 {window_hours} h："
                    f"{a[1]:02d}-{a[2]:02d} {a[3]:02d}:{a[4]} → {b[1]:02d}-{b[2]:02d} {b[3]:02d}:{b[4]}{b[5]}"
                )

        req = cfg.get("required_in_window")
        if req is None:
            req = list(loads.keys())
        for act in req:
            if act not in win_sec:
                errors.append(f"{win_doc} 窗口表缺少「{act}」——动作池/必跟动作没进窗表，排课容易漏核")

    # 3. 已作废口径回潮（legacy_forbidden）
    scan_docs = list(docs) + [d for d in (cfg.get("extra_scan_docs") or []) if d not in docs]
    if cfg.get("inventory_doc") and cfg["inventory_doc"] not in scan_docs:
        scan_docs.append(cfg["inventory_doc"])
    for rel in scan_docs:
        try:
            text = body_without_changelog(read_rel(rel))
        except FileNotFoundError:
            continue  # extra_scan_docs 允许不存在；docs 主列表不存在会在上方抛错
        for n, ln in numbered_lines(text):
            if any(w in ln for w in allow_words):
                continue
            for phrase in cfg.get("legacy_forbidden") or []:
                if phrase in ln:
                    errors.append(f"{rel}:{n} 出现已作废口径「{phrase}」（若非作废引用请改写；并确认文档无旧口径回潮）→ {ln.strip()[:90]}")

    # 4. 组数一致性（只认「N 组」明确写法，绝不拿后面的 kg 数字当组数）
    dose = cfg.get("dose") or {}
    if dose and win_doc:
        w_body = body_without_changelog(read_rel(win_doc))
        for act, n_sets in dose.items():
            pat = re.compile(re.escape(act) + r"[^｜|\n]{0,24}?(\d+)\s*组")
            m = pat.search(w_body)
            if not m:
                warns.append(f"{win_doc} 中找不到「{act}…N 组」，跳过组数比对")
            elif int(m.group(1)) != int(n_sets):
                errors.append(f"{win_doc} 写 {act} 为 {m.group(1)} 组，与配置 dose={n_sets} 组不一致")
        for rel in cfg.get("dose_docs") or []:
            try:
                text = body_without_changelog(read_rel(rel))
            except FileNotFoundError:
                continue
            for n, ln in numbered_lines(text):
                if any(w in ln for w in skip_words):
                    continue
                for act, n_sets in dose.items():
                    for m in re.finditer(re.escape(act) + r"[^｜|\n]{0,16}?(\d+)\s*组", ln):
                        if int(m.group(1)) != int(n_sets):
                            errors.append(f"{rel}:{n} 写「{act} {m.group(1)} 组」，与剂量口径 {n_sets} 组不一致 → {ln.strip()[:90]}")

    # 5. 暂停条件与排课冲突（pause_rules）
    for rule in cfg.get("pause_rules") or []:
        when_text = rule.get("when_text") or ""
        ex_name = rule.get("exercise") or ""
        if not when_text or not ex_name:
            continue
        allow = rule.get("allow") or ["暂停", "停", "不排", "不做", "砍", "跳过"]
        if not any(when_text in read_rel(rel) for rel in docs):
            continue
        for rel in docs:
            text = body_without_changelog(read_rel(rel))
            for n, ln in numbered_lines(text):
                if ex_name not in ln or "｜" in ln:
                    continue  # 「｜」全角竖线行视为读数回执而非处方
                if any(a in ln for a in allow):
                    continue
                if re.search(re.escape(ex_name) + r"[^|\n]{0,16}?\d+\s*[×x]\s*\d+", ln):
                    errors.append(f"{rel}:{n} 已声明「{when_text}」期间仍给「{ex_name}」排了组×次 → {ln.strip()[:90]}")

    # 6. 器械盘点覆盖（可限定在「## 一」实际在练小节）
    inv_doc = cfg.get("inventory_doc")
    inv_req = cfg.get("inventory_required") or []
    if inv_doc and inv_req:
        text = body_without_changelog(read_rel(inv_doc))
        sec, found = section_slice(text, cfg.get("inventory_heading"), cfg.get("inventory_next_heading"))
        if not found:
            errors.append(f"{inv_doc} 找不到器械盘点小节标题「{cfg.get('inventory_heading')}」")
        else:
            for item in inv_req:
                if item not in sec:
                    errors.append(f"{inv_doc} 的「{cfg.get('inventory_heading', '正文')}」小节没列「{item}」（动作池在用的机器必须进实际在练表，不能只出现在照片/库存小节）")

    return errors, warns


def run_self_test() -> None:
    clean_win = """# 速查-健身

## 〇、48 h 窗表

| 动作 / 肌群 | 上次 | 48 h 窗截止 | 现在能不能做 |
|---|---|---|---|
| 推胸 20 kg | 03-01 08:30 | 03-03 08:30 | ✅ |
| 下拉 30 kg | 03-01 09:15 | 03-03 09:15 | ✅ |
| 内收 20 kg | 03-01 10:00 | 03-03 10:00 | ✅ |

## 一、状态

推胸 20 kg × 2 组，内收 20 kg。
内收当前 20 kg。
"""
    # 给内收造一组组数比对：用 dose 检查「内收…N 组」
    clean_win_with_dose = clean_win.replace("内收当前 20 kg。", "内收当前 20 kg × 2 组。")
    clean_cards = "# 要点卡\n\n内收做法见卡片，当前配重见速查表。\n"
    clean_plan = "# 周计划\n\n今晚内收 20 kg × 2 组。\n"
    clean_inv = "# 器械盘点\n\n## 一、实际在练\n\n- 推胸机、下拉机\n\n## 二、照片库存\n\n- 内收机\n"

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        files = {
            "速查-健身.md": clean_win_with_dose,
            "训练动作要点卡.md": clean_cards,
            "周训练计划.md": clean_plan,
            "器械盘点.md": clean_inv,
        }
        for rel, txt in files.items():
            (root / rel).write_text(txt, encoding="utf-8")
        cfg = copy.deepcopy(EXAMPLE_CONFIG)
        cfg["loads"]["内收"] = {"current": 20, "forbidden": [30]}
        cfg["required_in_window"] = ["推胸", "下拉", "内收"]
        cfg["dose"] = {"内收": 2}
        cfg["legacy_forbidden"] = ["自重一律归家", "无档可降"]

        errors, warns = run_checks(cfg, root)
        assert not errors, f"干净样例不应报错：{errors}"

        def expect_err(mut_rel: str, mut_text: str, needle: str):
            orig = (root / mut_rel).read_text(encoding="utf-8")
            (root / mut_rel).write_text(mut_text, encoding="utf-8")
            try:
                errs, _ = run_checks(cfg, root)
            finally:
                (root / mut_rel).write_text(orig, encoding="utf-8")
            assert any(needle in e for e in errs), f"预期抓到「{needle}」，实际 errs={errs}"

        # a) 配重漂移在正文被抓住；版本记录里的旧值不报错
        expect_err("训练动作要点卡.md", clean_cards + "\n内收建议 30 kg 起步。\n", "配重漂移")
        clean_w_version = clean_win_with_dose + "\n## 版本记录\n\n- v0：内收曾用 30 kg。\n"
        (root / "速查-健身.md").write_text(clean_w_version, encoding="utf-8")
        errs, _ = run_checks(cfg, root)
        assert not errs, f"版本记录里的历史旧值不该报错：{errs}"
        (root / "速查-健身.md").write_text(clean_win_with_dose, encoding="utf-8")

        # b) 窗算术错误被抓
        bad_win = clean_win_with_dose.replace("| 下拉 30 kg | 03-01 09:15 | 03-03 09:15 |", "| 下拉 30 kg | 03-01 09:15 | 03-03 10:15 |")
        expect_err("速查-健身.md", bad_win, "不是 48 h")

        # c) 窗表缺动作被抓
        no_adduct = clean_win_with_dose.replace("| 内收 20 kg | 03-01 10:00 | 03-03 10:00 | ✅ |\n", "")
        expect_err("速查-健身.md", no_adduct, "缺少「内收」")

        # d) 作废口径回潮 vs 明确标注作废允许
        expect_err("周训练计划.md", clean_plan + "\n自重一律归家做。\n", "自重一律归家")
        ok_legacy = clean_plan + "\n旧规则「自重一律归家」已作废。\n"
        (root / "周训练计划.md").write_text(ok_legacy, encoding="utf-8")
        errs, _ = run_checks(cfg, root)
        assert not errs, f"带作废标记的引用不应报错：{errs}"
        (root / "周训练计划.md").write_text(clean_plan, encoding="utf-8")

        # e) 组数不符被抓，但 kg 配重不被误判成组数
        bad_dose = clean_plan.replace("内收 20 kg × 2 组", "内收 20 kg × 1 组")
        expect_err("周训练计划.md", bad_dose, "与剂量口径 2 组不一致")
        only_kg = "# 周计划\n\n内收 20 kg。\n"  # 没有「N 组」字样，不该拿 20 或别的数字当组数
        (root / "周训练计划.md").write_text(only_kg, encoding="utf-8")
        errs, _ = run_checks(cfg, root)
        assert not errs, f"未写组数时不应拿重量数字误判组数：{errs}"
        (root / "周训练计划.md").write_text(clean_plan, encoding="utf-8")

        # f) 暂停期误排（无 allow 词且写成 2×10）被抓
        pause_txt = clean_cards + "\n当前腰感未退。\n反向卷腹 2×10。\n"
        expect_err("训练动作要点卡.md", pause_txt, "仍给「反向卷腹」排了组×次")
        pause_ok = clean_cards + "\n当前腰感未退，反向卷腹暂停。\n"
        (root / "训练动作要点卡.md").write_text(pause_ok, encoding="utf-8")
        errs, _ = run_checks(cfg, root)
        assert not errs, f"暂停说明行不应被误判：{errs}"
        (root / "训练动作要点卡.md").write_text(clean_cards, encoding="utf-8")

        # g) 盘点只出现在「## 二」照片小节、不在「## 一」实际在练 → 报错
        bad_inv = clean_inv.replace("- 推胸机、下拉机", "- 推胸机")
        expect_err("器械盘点.md", bad_inv, "没列「下拉」")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="跨文档健身口径一致性检查（配重 / 窗算术 / 覆盖 / 作废口径 / 组数 / 暂停 / 盘点）")
    ap.add_argument("--config", default="fitness-facts.json", help="口径配置 JSON，默认 ./fitness-facts.json")
    ap.add_argument("--root", help="相对文档路径的根目录（默认取 --config 所在目录）")
    ap.add_argument("--init-config", help="把示例配置写到指定路径后退出")
    ap.add_argument("--force", action="store_true", help="--init-config 允许覆盖已有文件")
    ap.add_argument("--self-test", action="store_true", help="运行内联自测后退出")
    args = ap.parse_args(argv)

    if args.self_test:
        run_self_test()
        print("self-test ok: check_consistency.py")
        return 0

    if args.init_config:
        target = Path(args.init_config)
        if target.exists() and not args.force:
            print(f"{target} 已存在（不覆盖，加 --force 才覆盖）", file=sys.stderr)
            return 2
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(EXAMPLE_CONFIG, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("wrote", target)
        return 0

    cfg_path = Path(args.config)
    if not cfg_path.is_file():
        print(f"找不到配置文件 {cfg_path}（先用 --init-config {cfg_path} 生成模板）", file=sys.stderr)
        return 2
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        root = Path(args.root) if args.root else cfg_path.resolve().parent
        errors, warns = run_checks(cfg, root)
    except (OSError, ValueError) as e:
        print(f"配置/读取错误：{e}", file=sys.stderr)
        return 2

    for w in warns:
        print("⚠️  " + w)
    if errors:
        print()
        for e in errors:
            print("❌ " + e)
        print(f"\n共 {len(errors)} 处口径不平：先改唯一事实源/文档，再重跑本检查。")
        return 1
    print("✅ 健身文档口径一致（配重、窗口算术与覆盖、作废口径、组数、暂停规则、器械盘点）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
