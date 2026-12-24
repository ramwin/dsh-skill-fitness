#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把「纯事实训练记录 CSV」汇总成给 AI / 人看的分析包（只读、不写回任何事实文件）。

设计原则：
  - 只统计 CSV 里有的行；没有行 = 没练（没报 = 没做），绝不把计划当成完成；
  - `sets` 空、`reps` 写「未报」按「不知道」处理，不猜；
  - `warmup=1` 的热身/激活组不计入力量组数、周容量与动作趋势；
  - `muscle` 为「有氧」「全身」的行单独统计次数，不计力量组数；
  - 睡眠覆盖率太低（有睡眠读数的训练日不到 1/4）时，明确拒绝据此判断恢复不足。

用法：
    python3 training_analysis.py --csv 训练记录.csv --body-csv 身体读数.csv
    python3 training_analysis.py --csv 训练记录.csv --md          # 精简版（可直接贴给模型）
    python3 training_analysis.py --init --dir ./fitness-data      # 生成空 CSV 模板
    python3 training_analysis.py --self-test                      # 内联样例自测

退出码：0 正常 / 2 找不到输入文件或参数错误。
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import re
import sys
import tempfile
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from pathlib import Path

NON_STRENGTH = {"有氧", "全身"}
UNKNOWN_REPS = {"", "未报", "?", "unknown", "NA", "N/A"}

TRAIN_FIELDS = [
    "date", "slot", "start_time", "location", "exercise", "exercise_en", "muscle",
    "weight_kg", "sets", "reps", "rir", "duration_min", "warmup", "note",
]
BODY_FIELDS = ["date", "weight_kg", "waist_cm", "sleep_hours", "measure_context", "note"]


def parse_reps(text: str | None) -> list[int]:
    """'13/10' → [13,10]；'20（合计）' → [20]；'8-10' 区间与 '未报' → []（不猜）。"""
    out: list[int] = []
    for part in (text or "").split("/"):
        part = part.strip()
        if part in UNKNOWN_REPS:
            continue
        m = re.fullmatch(r"(\d+)\s*(?:[（(][^）)]*[）)])?", part)
        if m:
            out.append(int(m.group(1)))
    return out


def parse_sets(text: str | None) -> int:
    try:
        return max(0, int((text or "").strip()))
    except (ValueError, TypeError):
        return 0


def parse_float(text: str | None) -> float | None:
    s = (text or "").strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def find_default(candidates: list[Path]) -> Path | None:
    for p in candidates:
        if p.is_file():
            return p
    return None


def load_train(csv_path: Path) -> tuple[list[dict], list[str]]:
    rows: list[dict] = []
    issues: list[str] = []
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in ("date", "exercise", "muscle", "sets", "reps") if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{csv_path} 缺少必要列：{', '.join(missing)}（完整表头见 --init 模板）")
        for idx, r in enumerate(reader, start=2):
            try:
                d = dt.date.fromisoformat((r.get("date") or "").strip()[:10])
            except ValueError:
                issues.append(f"第 {idx} 行日期无法解析（{r.get('date')!r}），已跳过该行统计")
                continue
            w = parse_float(r.get("weight_kg"))
            r["_date"] = d
            r["_sets"] = parse_sets(r.get("sets"))
            r["_reps"] = parse_reps(r.get("reps"))
            r["_weight"] = 0.0 if w is None else w
            r["_weight_missing"] = w is None
            r["_warmup"] = (r.get("warmup") or "").strip() == "1"
            r["muscle"] = (r.get("muscle") or "").strip()
            r["exercise"] = (r.get("exercise") or "").strip()
            r["slot"] = (r.get("slot") or "").strip()
            rows.append(r)
    return sorted(rows, key=lambda r: r["_date"]), issues


def load_body(body_path: Path | None) -> list[dict]:
    if body_path is None or not body_path.exists():
        return []
    rows: list[dict] = []
    with body_path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            try:
                r["_date"] = dt.date.fromisoformat((r.get("date") or "").strip()[:10])
            except ValueError:
                continue
            for key in ("weight_kg", "waist_cm", "sleep_hours"):
                r["_" + key] = parse_float(r.get(key))
            rows.append(r)
    return sorted(rows, key=lambda r: r["_date"])


def strength_rows(rows: list[dict]) -> list[dict]:
    """正式力量组行（剔除热身/激活组与非力量行）。"""
    return [r for r in rows if r["muscle"] not in NON_STRENGTH and not r["_warmup"]]


def week_start(d: dt.date) -> dt.date:
    return d - dt.timedelta(days=d.weekday())


def fmt(d: dt.date) -> str:
    return d.strftime("%m-%d")


def fmt_kg(w: float) -> str:
    return "自重" if not w else ("%g kg" % w)


def fmt_rir(text: str | None) -> str:
    s = (text or "").strip()
    return s if s else "未报"


def render(rows: list[dict], body: list[dict], today: dt.date, csv_label: str,
           body_label: str | None, md_compact: bool, ref_sets: tuple[int, int],
           sleep_min: float, load_issues: list[str]) -> str:
    out = io.StringIO()
    p = lambda s="": print(s, file=out)  # noqa: E731

    p(f"# 训练记录分析包（截至 {today.isoformat()}）\n")
    if rows:
        d0, d1 = min(r["_date"] for r in rows), max(r["_date"] for r in rows)
        span = f"{d0.isoformat()} → {d1.isoformat()}"
    else:
        span = "暂无训练行"
    srows = strength_rows(rows)
    total_sets = sum(r["_sets"] for r in srows)
    cardio_n = sum(1 for r in rows if r["muscle"] in NON_STRENGTH)
    warmup_n = sum(1 for r in rows if r["_warmup"])
    p(f"- 数据源：`{csv_label}`（{len(rows)} 行有效记录：区间 {span}，{len({r['_date'] for r in rows})} 个有记录日；"
      f"正式力量 {total_sets} 组〔不含热身/激活与有氧球类〕、热身组 {warmup_n} 行、有氧/球 {cardio_n} 行）")
    p(f"- 恢复数据源：`{body_label}`（{len(body)} 行）" if body_label else "- 恢复数据源：未提供身体读数 CSV")
    p("- 口径：没有记录 = 没练（没报 = 没做）；`未报`/留空 = 不知道、不猜；RIR 一起报才算确认余量。\n")

    if not rows:
        p("## 提示\n\nCSV 里还没有训练数据行。请按 `日期 | 动作(中英) | 配重 | 组×次 | RIR` 让用户报数后追加；没报的动作不要补行。\n")

    # 一、周对账
    p("## 一、周对账（练了几次、每次几组；拆趟 vs 一趟做满一眼看穿）\n")
    weeks: dict[dt.date, dict] = defaultdict(
        lambda: {"days": set(), "sets": 0, "cardio": 0, "per_day": Counter(), "per_session": Counter()}
    )
    for r in rows:
        w = weeks[week_start(r["_date"])]
        if r["muscle"] in NON_STRENGTH:
            w["cardio"] += 1
            continue
        if r["_warmup"]:
            continue
        w["days"].add(r["_date"])
        w["sets"] += r["_sets"]
        w["per_day"][r["_date"]] += r["_sets"]
        w["per_session"][(r["_date"], r["slot"])] += r["_sets"]
    p("| 周（周一～周日） | 训练日 | 力量组数 | 有氧/球(行) | 单日最多组 | 趟数与平均组数 |")
    p("|---|---|---|---|---|---|")
    for w in sorted(weeks):
        x = weeks[w]
        days = len(x["days"])
        top = max(x["per_day"].values()) if x["per_day"] else 0
        sessions = len(x["per_session"])
        shape = f"{sessions} 趟（平均 {x['sets'] / sessions:.1f} 组/趟）" if sessions else "—"
        p(f"| {fmt(w)}–{fmt(w + dt.timedelta(days=6))} | {days} | {x['sets']} | {x['cardio'] or '—'} | {top} | {shape} |")
    p("\n> 参考区间（建议值，可调）：每周 3–4 次、单次 6–8 组（精简档可 6 组 / 15–18 min）。\n")

    # 二、肌群周容量
    p("## 二、肌群周容量（组/周；空格 = 那周没练这个部位）\n")
    m_weeks = sorted({week_start(r["_date"]) for r in srows})
    muscles = sorted({r["muscle"] for r in srows})
    if muscles:
        grid: dict[str, Counter] = {m: Counter() for m in muscles}
        for r in srows:
            grid[r["muscle"]][week_start(r["_date"])] += r["_sets"]
        p("| 肌群 | " + " | ".join(fmt(w) for w in m_weeks) + " | 合计 |")
        p("|---|" * (len(m_weeks) + 2))
        for m in muscles:
            cells = [str(grid[m][w]) if grid[m][w] else "" for w in m_weeks]
            p(f"| {m} | " + " | ".join(cells) + f" | {sum(grid[m].values())} |")
        p(f"\n> 参考（建议值）：起步 6–9 组/肌群/周，逐步往增肌常见区间 {ref_sets[0]}–{ref_sets[1]} 组/肌群/周推进。"
          "同一肌群不同动作要合并看这个表（如腿举与腿屈伸都算股四头），别只看单动作。\n")
    else:
        p("- 暂无正式力量组记录。\n")

    # 三、动作趋势
    p("## 三、动作趋势（同机同功能才有可比性；换机/换把位请用不同动作名）\n")
    by_ex: dict[str, list[dict]] = defaultdict(list)
    for r in srows:
        by_ex[r["exercise"]].append(r)
    if by_ex:
        p("| 动作 | 肌群 | 课次 | 最近日期 | 最大配重 | 最近 3 次（配重 × 次数 @RIR） |")
        p("|---|---|---|---|---|---|")
        for ex, rs in sorted(by_ex.items(), key=lambda kv: -len(kv[1])):
            rs = sorted(rs, key=lambda r: (r["_date"], r.get("start_time") or ""))
            last = rs[-1]
            tail = " → ".join(
                "%s %s×%s @RIR %s" % (
                    fmt(r["_date"]),
                    fmt_kg(r["_weight"]),
                    "/".join(str(x) for x in r["_reps"]) or "未报",
                    fmt_rir(r.get("rir")),
                )
                for r in rs[-3:]
            )
            mus = last["muscle"]
            p(f"| {ex} | {mus} | {len(rs)} | {fmt(last['_date'])} | {fmt_kg(max(r['_weight'] for r in rs))} | {tail} |")
        p("\n> 判读提醒：RIR 显示「未报」时，次数达标不等于已确认 @RIR 2 可加档；降档修动作不算重量 PR。\n")
    else:
        p("- 暂无正式力量组趋势。\n")

    # 四、断档
    p("## 四、断档（按有读数的正式训练日算，距今多少天没做；别只看热门动作）\n")
    last_seen: dict[str, tuple[dt.date, str]] = {}
    for r in srows:
        ex = r["exercise"]
        if ex not in last_seen or r["_date"] > last_seen[ex][0]:
            last_seen[ex] = (r["_date"], r["muscle"])
    if last_seen:
        p("| 动作 | 肌群 | 最近一次（日期） | 已过天数 |")
        p("|---|---|---|---|")
        for ex, (d, mus) in sorted(last_seen.items(), key=lambda kv: kv[1][0]):
            p(f"| {ex} | {mus} | {d.isoformat()} | {(today - d).days} |")
        p("\n> 断档天数多 ≠ 一定要马上补双倍组：先查它是「漏排的配件/保底槽」还是「因伤暂停的动作」，再按窗表安排。\n")
    else:
        p("- 暂无断档数据。\n")

    # 五、体重与恢复
    p("## 五、体重与恢复（没有恢复侧数据就判断不了「练少了还是恢复不够」）\n")
    if not body:
        p("- 没有身体读数 ⇒ 恢复侧无数据，**不能**据此判断是练过量还是恢复不足；建议补记睡眠与晨空腹体重。\n")
    else:
        p("| 日期 | 体重 kg | 腰围 cm | 有效睡眠 h | 测量口径 | 备注 |")
        p("|---|---|---|---|---|---|")
        for b in body[-30:]:
            p("| %s | %s | %s | %s | %s | %s |" % (
                b["_date"].isoformat(),
                "%g" % b["_weight_kg"] if b["_weight_kg"] is not None else "",
                "%g" % b["_waist_cm"] if b["_waist_cm"] is not None else "",
                "%.2f" % b["_sleep_hours"] if b["_sleep_hours"] is not None else "",
                b.get("measure_context") or "", b.get("note") or ""))
        if len(body) > 30:
            p(f"\n（仅展示最近 30 条，共 {len(body)} 条）")
        train_dates = {r["_date"] for r in rows}
        covered_dates = {b["_date"] for b in body if b["_sleep_hours"] is not None and b["_date"] in train_dates}
        nights = [b["_sleep_hours"] for b in body if b["_sleep_hours"] is not None]
        short = sum(1 for h in nights if h < sleep_min)
        p(f"\n- 有训练记录的日子共 {len(train_dates)} 天，其中**当天有睡眠读数 {len(covered_dates)} 天**；"
          f"全部 {len(nights)} 晚睡眠记录中低于 {sleep_min:g} h 的有 {short} 晚。")
        denom = len(train_dates) if train_dates else max(1, len(body))
        numer = len(covered_dates) if train_dates else len(nights)
        if numer / denom < 0.25 or not nights:
            p("- ⚠️ **睡眠读数覆盖率太低** ⇒ **不能**据此判断「练过量/恢复不足」；先把训练日前夜睡眠记起来。")
        else:
            p("- 睡眠读数覆盖率够做初步对照，但仍需结合主观精力与三条恢复信号（次数掉 >10% / 酸紧影响幅度 / 关节信号）。")
        contexts = { (b.get("measure_context") or "") for b in body if b["_weight_kg"] is not None }
        morning_w = [b["_weight_kg"] for b in body if b["_weight_kg"] is not None and "晨" in (b.get("measure_context") or "")]
        if len(morning_w) >= 2:
            p(f"- 同口径「晨空腹」体重区间：{min(morning_w):g}–{max(morning_w):g} kg（首 {morning_w[0]:g} → 末 {morning_w[-1]:g} kg）。")
        elif len(contexts) > 1:
            p("- ⚠️ 体重混了不同 `measure_context`（如晨空腹与晚间饭后），不可直接连成趋势线比较；只看同口径序列。")
        p("")

    # 六、数据缺口
    problems: list[str] = list(load_issues)
    seen = set()
    for r in rows:
        key = (r["date"], r["slot"], r["exercise"], r.get("weight_kg") or "", r.get("start_time") or "")
        if key in seen and not r["start_time"] and not r["_warmup"]:
            problems.append(f"疑似重复行：{r['date']} {r['slot']} {r['exercise']}（若同日同重量练两次请补 start_time 区分）")
        seen.add(key)
        if r["_date"] > today:
            problems.append(f"{r['date']} {r['exercise']} 日期晚于 --today {today.isoformat()}")
        if r["muscle"] not in NON_STRENGTH:
            if r["_sets"] == 0 and not r["_warmup"]:
                problems.append(f"{r['date']} {r['exercise']} 没记组数（会少算周容量）")
            if not r["_reps"]:
                problems.append(f"{r['date']} {r['exercise']} 没记有效每组次数")
            if r["_weight_missing"] and not r["_warmup"]:
                problems.append(f"{r['date']} {r['exercise']} weight_kg 为空或非数字（自重请填 0，漏记请核对）")
    if md_compact:
        p("## 六、数据缺口摘要\n")
        p(f"- 共 {len(problems)} 条待核对缺口/格式提示（完整清单去掉 `--md` 查看）。")
        for item in problems[:10]:
            p("- " + item)
        if len(problems) > 10:
            p(f"- ……另有 {len(problems) - 10} 条")
        p("")
    else:
        p("## 六、数据缺口（这些地方 AI 读不到，不等于用户没练）\n")
        if problems:
            for item in problems:
                p("- " + item)
        else:
            p("- 未发现缺组数/次数/配重或日期异常。")
        p("\n> 注意：「CSV 里缺列」与「计划里排了但没报回执」是两回事——后者按「未做」处理，本来就不该进 CSV。\n")

    return out.getvalue()


def init_files(directory: Path, force: bool) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []
    for name, fields in (("训练记录.csv", TRAIN_FIELDS), ("身体读数.csv", BODY_FIELDS)):
        p = directory / name
        if p.exists() and not force:
            raise FileExistsError(f"{p} 已存在（不覆盖；确需重建请加 --force）")
        with p.open("w", encoding="utf-8", newline="") as f:
            csv.DictWriter(f, fieldnames=fields).writeheader()
        created.append(p)
    return created


def run_self_test() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        paths = init_files(root, force=False)
        assert len(paths) == 2
        # 空 CSV 分析不崩
        empty_out = render([], [], dt.date(2026, 3, 10), "empty.csv", None, False, (10, 20), 6.5, [])
        assert "暂无训练行" in empty_out and "覆盖率" in empty_out or "没有身体读数" in empty_out

        sample_rows = [
            # 日期, 时段, 时刻, 地点, 动作, EN, 肌群, kg, 组, 次, RIR, 时长, 热身, 备注
            ["2026-03-01", "早", "08:30", "健身房", "坐姿腿弯举", "Leg Curl", "腘绳", "20", "2", "10/9", "2/2", "", "0", ""],
            ["2026-03-01", "早", "08:30", "健身房", "坐姿腿弯举", "Leg Curl", "腘绳", "10", "1", "10", "5", "", "1", "热身激活"],
            ["2026-03-01", "早", "08:50", "健身房", "高位下拉", "Lat Pulldown", "背阔", "30", "2", "8/7", "1/0", "", "0", ""],
            ["2026-03-02", "晚", "19:00", "健身房", "自行车", "Stationary Bike", "有氧", "0", "1", "未报", "", "20", "0", ""],
            ["2026-03-03", "晚", "19:00", "健身房", "坐姿腿弯举", "Leg Curl", "腘绳", "20", "2", "8/8", "未报", "", "0", ""],
        ]
        csv_path = root / "训练记录.csv"
        with csv_path.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(TRAIN_FIELDS)
            w.writerows(sample_rows)
        body_rows = [
            ["2026-03-01", "80.0", "95", "7.45", "晨空腹", ""],
            ["2026-03-01", "81.2", "", "", "晚间饭后", "第二行同天测试解析"],
            ["2026-03-03", "", "", "6.2", "欠觉", "睡少"],
        ]
        body_path = root / "身体读数.csv"
        with body_path.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(BODY_FIELDS)
            w.writerows(body_rows)

        rows, issues = load_train(csv_path)
        body = load_body(body_path)
        assert len(rows) == 5 and not issues
        assert parse_reps("10/9") == [10, 9] and parse_reps("8-10") == [] and parse_reps("20（合计）") == [20]
        srows = strength_rows(rows)
        assert len(srows) == 3, f"热身与有氧应被剔除，实际 {len(srows)}"
        text = render(rows, body, dt.date(2026, 3, 10), str(csv_path), str(body_path), False, (10, 20), 6.5, issues)
        assert "正式力量 6 组" in text, text[:600]
        assert "腘绳" in text
        # 热身 10 kg 不应出现在动作趋势里（趋势只有 20 kg）
        trend_sec = text.split("## 三、动作趋势")[1].split("## 四、")[0]
        assert "10 kg" not in trend_sec and "20 kg" in trend_sec, trend_sec
        assert "@RIR 2/2" in trend_sec and "@RIR 未报" in trend_sec
        assert "@RIR 2/2" in text
        assert "| 高位下拉 | 背阔 | 2026-03-01 | 9 |" in text
        assert "不同 `measure_context`" in text
        clean_body = [
            {"_date": dt.date(2026, 3, 1), "_weight_kg": 80.0, "_waist_cm": 95.0, "_sleep_hours": 7.4, "measure_context": "晨空腹", "note": ""},
            {"_date": dt.date(2026, 3, 3), "_weight_kg": 79.5, "_waist_cm": None, "_sleep_hours": 6.2, "measure_context": "晨空腹", "note": ""},
        ]
        clean_out = render(rows, clean_body, dt.date(2026, 3, 10), "x", "y", False, (10, 20), 6.5, [])
        assert "晨空腹」体重区间：79.5–80" in clean_out and "低于 6.5 h 的有 1 晚" in clean_out

        # 睡眠覆盖率不足：5 个不同训练日只有 1 天有睡眠（1/5 = 20% < 25%）
        low_csv = root / "low.csv"
        with low_csv.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(TRAIN_FIELDS)
            for i in range(5):
                w.writerow([f"2026-03-0{i + 1}", "早", "08:00", "家", "俯卧撑", "Push-up", "胸", "0", "2", "10/10", "2/2", "", "0", ""])
        low_body_csv = root / "low_body.csv"
        with low_body_csv.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(BODY_FIELDS)
            w.writerow(["2026-03-01", "80", "", "7.0", "晨空腹", ""])
        low_rows, _ = load_train(low_csv)
        low_body = load_body(low_body_csv)
        low_out = render(low_rows, low_body, dt.date(2026, 3, 10), "x", "y", True, (10, 20), 6.5, [])
        assert "睡眠读数覆盖率太低" in low_out and "不能" in low_out

        # 缺文件 / 缺列报错路径
        bad_csv = root / "bad.csv"
        bad_csv.write_text("date,exercise\n2026-03-01,推\n", encoding="utf-8")
        try:
            load_train(bad_csv)
        except ValueError as e:
            assert "缺少必要列" in str(e)
        else:
            raise AssertionError("缺列 CSV 应抛 ValueError")

        # --init 不覆盖保护
        try:
            init_files(root, force=False)
        except FileExistsError:
            pass
        else:
            raise AssertionError("重复 --init 默认应拒绝覆盖")

        # 验证 CLI main 自测不抛
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["--csv", str(csv_path), "--body-csv", str(body_path), "--today", "2026-03-10"])
        assert rc == 0 and "训练记录分析包" in buf.getvalue()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="纯事实训练 CSV → 周对账 / 肌群容量 / 动作趋势 / 断档 / 恢复分析包")
    ap.add_argument("--csv", help="训练记录.csv 路径（不给则自动找 ./训练记录.csv、./fitness-data/训练记录.csv 等）")
    ap.add_argument("--body-csv", help="身体读数.csv 路径（默认同目录下的 身体读数.csv，可不存在）")
    ap.add_argument("--md", action="store_true", help="精简输出（缺口只给前 10 条，方便直接贴给 AI）")
    ap.add_argument("--today", help="YYYY-MM-DD，用来算断档天数与是否未来日期；默认今天")
    ap.add_argument("--sleep-min", type=float, default=6.5, help="欠觉参考阈值（小时，建议值可调），默认 6.5")
    ap.add_argument("--ref-muscle-sets", default="10:20", help="肌群周容量参考区间 MIN:MAX，默认 10:20")
    ap.add_argument("--init", action="store_true", help="只生成空 CSV 模板，不做分析")
    ap.add_argument("--dir", default=".", help="--init 输出目录，默认当前目录")
    ap.add_argument("--force", action="store_true", help="允许 --init 覆盖已存在的 CSV")
    ap.add_argument("--self-test", action="store_true", help="运行内联样例自测后退出")
    args = ap.parse_args(argv)

    if args.self_test:
        run_self_test()
        print("self-test ok: training_analysis.py")
        return 0

    if args.init:
        try:
            created = init_files(Path(args.dir), args.force)
        except OSError as e:
            print(f"初始化失败：{e}", file=sys.stderr)
            return 2
        for p in created:
            print("wrote", p)
        return 0

    cwd = Path.cwd()
    csv_path = Path(args.csv) if args.csv else find_default([
        cwd / "训练记录.csv", cwd / "fitness-data" / "训练记录.csv", cwd / "data" / "训练记录.csv",
    ])
    if csv_path is None or not csv_path.is_file():
        print("找不到训练记录 CSV。先用 --init --dir ./fitness-data 生成模板，或用 --csv 指定路径。", file=sys.stderr)
        return 2
    body_path = Path(args.body_csv) if args.body_csv else find_default([
        csv_path.parent / "身体读数.csv", cwd / "身体读数.csv", cwd / "fitness-data" / "身体读数.csv",
    ])

    try:
        today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
        m_min, m_max = (int(x) for x in args.ref_muscle_sets.split(":"))
        rows, issues = load_train(csv_path)
    except (ValueError, OSError) as e:
        print(f"读取失败：{e}", file=sys.stderr)
        return 2
    body = load_body(body_path)
    print(render(rows, body, today, str(csv_path), str(body_path) if body_path else None,
                 args.md, (m_min, m_max), args.sleep_min, issues), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
