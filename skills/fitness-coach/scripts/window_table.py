#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成「今天能练什么」恢复窗清单（Markdown / JSON）：配件与主项一视同仁。

解决两个高频失误：
  1. 只把主项写进窗表，外展/内收/核心/后链被当「可砍配件」漏核而长期欠账 → 按 pool 全量输出；
  2. 把 48 h 当铁律卡死（差 1 小时让人干等）→ 默认支持容差放行（±2–4 h 内），
     但「腰/关节信号、探档、上次 RIR 0–1 或满负荷」不套容差；关节/放射信号直接硬停。

输入：--plan plan.json（动作池 + 可选 last 上次读数）
可选：--from-csv 训练记录.csv（自动从事实 CSV 取每个动作最近一次非热身读数的时刻与最小 RIR，
      CSV 里有而 plan 里没写的动作也会一并补进清单，防止漏列）。

用法：
    python3 window_table.py --init-plan ./plan.json
    python3 window_table.py --plan ./plan.json --now 2026-03-02T12:00
    python3 window_table.py --plan ./plan.json --from-csv ./训练记录.csv
    python3 window_table.py --self-test
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

SLOT_DEFAULT_HOUR = {"早": 8, "中": 12, "晚": 19, "夜": 21, "全天": 12}
HARD_SIGNALS = {"joint", "radiating", "pain", "nerve", "关节", "关节痛", "放射", "麻"}
WAIST_SIGNALS = {"waist", "lumbar", "腰", "腰酸", "下背"}

EXAMPLE_PLAN = {
    "window_hours": 48,
    "tolerance_hours": 3,
    "signal_window_hours": 72,
    "exercises": [
        {"name": "坐姿推胸", "en": "Chest Press", "direction": "双手向前水平推", "muscle": "胸",
         "load": "20 kg", "sets_reps": "2×8–10", "rir_target": 2},
        {"name": "高位下拉", "en": "Lat Pulldown", "direction": "横杆往下拉到锁骨/上胸", "muscle": "背阔",
         "load": "30 kg", "sets_reps": "2×8–12", "rir_target": 2},
        {"name": "坐姿腿弯举", "en": "Leg Curl", "direction": "脚跟往臀勾", "muscle": "腘绳",
         "load": "20 kg", "sets_reps": "2×8–10", "rir_target": 2},
        {"name": "外展", "en": "Hip Abduction", "direction": "两膝往外撑", "muscle": "臀中",
         "load": "25 kg", "sets_reps": "2×10–15", "rir_target": 2},
        {"name": "死虫", "en": "Dead Bug", "direction": "对侧手脚伸远、腰贴地", "muscle": "核心抗伸展",
         "load": "自重", "sets_reps": "2×6–8/侧", "rir_target": 2},
    ],
    "last": {
        "坐姿推胸": {"time": "2026-03-01T08:30", "rir": 2, "note": "20 kg × 2 组 10/9"},
        "坐姿腿弯举": {"time": "2026-03-01T09:30", "rir": 0, "note": "20 kg × 2 组 8/6"},
        "外展": {"time": "2026-02-27T19:00", "rir": 2, "note": "25 kg × 2 组 12/12"},
    },
}


def example_plan() -> dict:
    tpl = Path(__file__).resolve().parent.parent / "templates" / "plan.example.json"
    if tpl.is_file():
        try:
            data = json.loads(tpl.read_text(encoding="utf-8"))
            data.setdefault("signal_window_hours", 72)
            return data
        except (OSError, ValueError):
            pass
    return json.loads(json.dumps(EXAMPLE_PLAN, ensure_ascii=False))


def parse_iso(value: str) -> dt.datetime | None:
    s = (value or "").strip().replace(" ", "T", 1)
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(s)
    except ValueError:
        return None


def min_rir_from(value) -> int | None:
    """从 int / '2/1' / '未报' 里提取最小余量（最小 RIR 代表该次练得最狠的一组）。"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    nums = [int(x) for x in re.findall(r"\d+", str(value))]
    return min(nums) if nums else None


def parse_csv_last_time(row: dict) -> tuple[dt.datetime | None, bool]:
    """返回 (datetime, 是否精确时刻)。start_time 支持 HH:MM 或完整 datetime；没有则按 slot 粗算。"""
    d_str = (row.get("date") or "").strip()[:10]
    st = (row.get("start_time") or "").strip()
    if st:
        if "T" in st or " " in st:
            full = parse_iso(st)
            if full is not None:
                return full, True
        m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", st)
        if m and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d_str):
            return dt.datetime.fromisoformat(f"{d_str}T{int(m.group(1)):02d}:{m.group(2)}:00"), True
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d_str):
        hour = SLOT_DEFAULT_HOUR.get((row.get("slot") or "").strip(), 12)
        return dt.datetime.fromisoformat(f"{d_str}T{hour:02d}:00:00"), False
    return None, False


def last_from_csv(csv_path: Path, exercises: list[dict] | None = None) -> dict:
    """按动作名精确匹配 CSV `exercise`；匹配不到时尝试按 plan `en` 匹配 `exercise_en`。"""
    exercises = exercises or []
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if (r.get("warmup") or "").strip() != "1"]
    en_by_name = {e.get("name"): e.get("en") for e in exercises if e.get("en")}
    out: dict[str, dict] = {}
    for r in rows:
        key = (r.get("exercise") or "").strip()
        matched = None
        if key in {e.get("name") for e in exercises}:
            matched = key
        else:
            for name, en in en_by_name.items():
                if en and (r.get("exercise_en") or "").strip() == en:
                    matched = name
                    break
        target_key = matched or key
        if not target_key:
            continue
        when, exact = parse_csv_last_time(r)
        if when is None:
            continue
        prev = out.get(target_key)
        if prev is None or when > prev["_dt"]:
            rir = min_rir_from(r.get("rir"))
            note_bits = []
            w = (r.get("weight_kg") or "").strip()
            if w:
                note_bits.append(("自重" if w in ("0", "0.0") else f"{w} kg"))
            sets, reps = (r.get("sets") or "").strip(), (r.get("reps") or "").strip()
            if sets or reps:
                note_bits.append(f"{sets or '?'}×{reps or '未报'}")
            if r.get("note"):
                note_bits.append(str(r["note"]).strip())
            out[target_key] = {
                "_dt": when,
                "time": when.isoformat(timespec="minutes"),
                "muscle": (r.get("muscle") or "").strip(),
                "rir": rir,
                "approx": not exact,
                "note": "，".join(note_bits),
            }
    return out


def compute_windows(plan: dict, now: dt.datetime, csv_last: dict | None = None) -> list[dict]:
    window_hours = float(plan.get("window_hours", 48))
    tolerance_hours = float(plan.get("tolerance_hours", 3))
    signal_window_hours = float(plan.get("signal_window_hours", 72))
    exercises: list[dict] = [dict(e) for e in plan.get("exercises", [])]
    last_map: dict[str, dict] = {k: dict(v) for k, v in (plan.get("last") or {}).items() if isinstance(v, dict)}
    csv_last = csv_last or {}

    # 合并 CSV 上次与 plan 显式 last：plan 里显式写的 last 优先级更高（可用于补写信号/暂停/探档标记），
    # 但若 plan 的 last 只有 signal 等标记而没有 time，仍从 CSV 继承 time/rir。
    known_names = {e.get("name") for e in exercises}
    for name in sorted(set(csv_last) | set(last_map)):
        if name in known_names:
            continue
        # CSV 里有、但 plan 动作池没列的动作也补进来（防止漏核配件）
        base: dict = {
            "name": name,
            "muscle": csv_last.get(name, {}).get("muscle") or "未标肌群",
            "load": "见记录",
            "sets_reps": "按速查表",
        }
        exercises.append(base)
        known_names.add(name)

    def merged_last(name: str, ex: dict) -> dict:
        base: dict = {}
        base.update(csv_last.get(name, {}))
        if isinstance(ex.get("last"), dict):
            base.update(ex["last"])
        if isinstance(last_map.get(name), dict):
            override = last_map[name]
            for k, v in override.items():
                base[k] = v
        return base

    norm_last: dict[str, dict] = {}
    for ex in exercises:
        name = ex["name"]
        m = merged_last(name, ex)
        dt_obj = m.get("_dt") or parse_iso(str(m.get("time") or ""))
        min_rir = m.get("min_rir")
        if min_rir is None:
            min_rir = min_rir_from(m.get("rir"))
        norm_last[name] = {
            "dt": dt_obj,
            "min_rir": min_rir,
            "time_str": dt_obj.strftime("%m-%d %H:%M") if dt_obj else "无记录",
            "note": m.get("note") or "",
            "approx": bool(m.get("approx", False)),
            "rir": m.get("rir"),
            "sets_at_limit": bool(m.get("sets_at_limit", False)),
            "signal": (m.get("signal") or "").strip(),
            "paused": bool(m.get("paused", False)),
            "block_reason": m.get("block_reason") or ex.get("block_reason") or "",
            "ex_paused": bool(ex.get("paused", False)),
            "probe": bool(m.get("probe", False) or ex.get("probe", False)),
        }

    # 同肌群合并窗：找出每个肌群最近的一次动作与其来源
    muscle_latest: dict[str, tuple[dt.datetime, str, dict]] = {}
    for ex in exercises:
        mus = ex.get("muscle") or ex["name"]
        nl = norm_last[ex["name"]]
        if nl["dt"] is not None:
            cur = muscle_latest.get(mus)
            if cur is None or nl["dt"] > cur[0]:
                muscle_latest[mus] = (nl["dt"], ex["name"], nl)

    rows_out: list[dict] = []
    for ex in exercises:
        name = ex["name"]
        en = ex.get("en") or ""
        direction = ex.get("direction") or ""
        label = " ".join(x for x in (name, en) if x)
        if direction:
            label += f"（{direction}）"
        mus = ex.get("muscle") or name
        nl = norm_last[name]

        # 1) 暂停 / 硬停信号优先（按本动作自身状态）
        if nl["paused"] or nl["ex_paused"] or nl["block_reason"]:
            reason = nl["block_reason"] or "标记为暂停（信号/计划性停做）"
            rows_out.append({
                "name": name, "exercise": label, "muscle": mus, "last": "—", "until": "—",
                "status": "⏸ 暂停", "can_train": False, "reason": reason, "prescription": "",
            })
            continue
        if nl["signal"].lower() in HARD_SIGNALS or nl["signal"] in HARD_SIGNALS:
            rows_out.append({
                "name": name, "exercise": label, "muscle": mus, "last": nl["time_str"], "until": "—",
                "status": "❌ 硬停（信号）", "can_train": False,
                "reason": f"存在关节/单侧/放射类信号（{nl['signal']}），需症状消失并评估后再恢复，不按时长自动放行",
                "prescription": "",
            })
            continue

        rx = ""
        if ex.get("load") or ex.get("sets_reps"):
            parts = []
            if ex.get("load"):
                parts.append(str(ex["load"]))
            if ex.get("sets_reps"):
                sr = str(ex["sets_reps"])
                parts.append(f"× {sr}" if not sr.startswith("×") else sr)
            rt = ex.get("rir_target", 2)
            rx = (" ".join(parts) + f" @RIR {rt}") if parts else ""

        # 2) 计算动作窗与同肌群合并窗的较晚基准（即使本动作没练过，也要受同肌群窗约束！）
        mus_tuple = muscle_latest.get(mus)
        basis = "本动作"
        ref_dt = nl["dt"]
        ref_nl = nl
        if mus_tuple is not None and (nl["dt"] is None or mus_tuple[0] > nl["dt"]):
            ref_dt = mus_tuple[0]
            basis = f"同肌群「{mus_tuple[1]}」"
            ref_nl = mus_tuple[2]

        # 本动作与同肌群来源都未记录 → 纯未建档、无窗限制
        def init_rx() -> str:
            if ex.get("load"):
                return f"起始参考 {ex['load']}：热身 1×8–10 后用该档试 1 组 × 8–10 次自评 RIR（首课建档组数保守）"
            return "保守轻档热身 1×8–10（RIR 5+）→ 正式试 1 组 × 8–10 次找 RIR 2 档位"

        if ref_dt is None:
            rx_init = init_rx()
            rows_out.append({
                "name": name, "exercise": label, "muscle": mus, "last": "未记录（未建档）", "until": "已开",
                "status": "🆕 未建档", "can_train": True,
                "reason": "本动作与同肌群均无已报训练记录 ⇒ 无窗限制；按首次试档流程用 1 组找出 RIR 2 档位（未报=未做，不脑补）",
                "prescription": rx_init,
            })
            continue

        sig = nl["signal"] or (ref_nl["signal"] if ref_nl is not nl else "")
        waist_keys = {s.lower() for s in WAIST_SIGNALS}
        is_waist = sig.lower() in waist_keys
        hours_req = signal_window_hours if is_waist else window_hours

        strict_reasons: list[str] = []
        if nl["min_rir"] is not None and nl["min_rir"] <= 1:
            strict_reasons.append(f"本动作上次最小 RIR {nl['min_rir']}（RIR 0–1）")
        if ref_nl is not nl and ref_nl["min_rir"] is not None and ref_nl["min_rir"] <= 1:
            strict_reasons.append(f"同肌群「{mus}」最近由「{mus_tuple[1]}」练到最小 RIR {ref_nl['min_rir']}")
        if nl["sets_at_limit"] or (ref_nl is not nl and ref_nl["sets_at_limit"]):
            strict_reasons.append("上次满负荷多组")
        if nl["probe"] or plan.get("probe_today"):
            strict_reasons.append("探档（试新重量）")
        if is_waist:
            strict_reasons.append(f"腰信号（{sig}，按 {hours_req:g} h 且确认无感）")
        elif sig:
            strict_reasons.append(f"酸紧/恢复信号未消（{sig}，按足 {window_hours:g} h）")

        strict = bool(strict_reasons)
        strict_until = ref_dt + dt.timedelta(hours=hours_req)
        tol_until = strict_until - dt.timedelta(hours=tolerance_hours)
        approx_mark = "（时刻未报，按时段粗算）" if nl["approx"] and basis == "本动作" else ""

        if now >= strict_until:
            can = True
            if nl["dt"] is None:
                status = "🆕 未建档"
                reason = f"本动作未练过，{mus}肌群窗已满 {hours_req:g} h；可试档 1 组，注意与已练同肌群合并算今日量"
            else:
                status = "✅ 可练"
                reason = f"{basis}窗已满 {hours_req:g} h" + ("（按同肌群最近时刻算）" if basis != "本动作" else "")
        elif not strict and now >= tol_until:
            diff_h = (strict_until - now).total_seconds() / 3600
            can = True
            if nl["dt"] is None:
                status = "🆕 未建档"
                reason = f"本动作未练过，{mus}肌群差 {diff_h:.1f} h 满窗（容差内）；可试档 1 组并计今日量"
            else:
                status = "✅ 可练（容差）"
                reason = f"距 {hours_req:g} h 刻度还差 {diff_h:.1f} h，在 ±{tolerance_hours:g} h 容差内放行；前提是无三条恢复信号"
        else:
            can = False
            rem_h = (strict_until - now).total_seconds() / 3600
            status = "❌ 窗未到"
            reason = (f"{basis}窗还差 {rem_h:.1f} h 到点" if basis != "本动作" else f"还差 {rem_h:.1f} h 到窗口")
            if nl["dt"] is None:
                reason = f"本动作虽未练，但{mus}肌群" + reason
            if strict_reasons:
                reason += "（不套容差：" + "、".join(strict_reasons) + "）"

        if nl["dt"] is None:
            last_txt = f"本动作未记录（{basis}：{ref_dt.strftime('%m-%d %H:%M')}）"
        else:
            last_txt = nl["time_str"] + approx_mark + (f"（{nl['note']}）" if nl["note"] else "")

        rows_out.append({
            "name": name, "exercise": label, "muscle": mus, "last": last_txt,
            "until": strict_until.strftime("%m-%d %H:%M") + ("（严）" if strict else ""),
            "status": status, "can_train": can, "reason": reason, "prescription": (init_rx() if nl["dt"] is None else rx),
        })
    return rows_out


def render_markdown(rows: list[dict], now: dt.datetime, window_hours: float, tolerance_hours: float) -> str:
    lines = [
        f"# 今天能练什么（48 h 恢复窗核对表 · 快照 {now.strftime('%Y-%m-%d %H:%M')}）",
        "",
        "| 动作（中文 + English + 方向） | 肌群 | 上次 | 窗截止 | 现在能不能做 | 参考处方 |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        status_reason = r["status"] + "：" + r["reason"]
        rx_txt = (r["prescription"] or "—").replace(" × ", "，", 1) if r["prescription"] else "—"
        lines.append(f"| {r['exercise']} | {r['muscle']} | {r['last']} | {r['until']} | {status_reason} | {rx_txt} |")
    lines += [
        "",
        "> **使用纪律**：",
        "> 1. **配件与主项一视同仁**：本表把动作池全部列出（含外展/内收/核心/后链）；排课先锁核心/后链保底槽，再用主项填剩余组数，不要先排完主项才看配件。",
        f"> 2. **48 h 是刻度不是门槛**：默认按 {window_hours:g} h 排，非严格情形差 ±{tolerance_hours:g} h 直接按恢复信号放行；"
        "不套容差的情形：腰/关节信号、探档、上次 RIR 0–1 或满负荷多组。",
        "> 3. **三条恢复信号才是真判据**：① 同动作次数掉 >10%（或同重明显更重感）；② 酸/紧到影响动作幅度；③ 关节/单侧/放射痛（第 ③ 条硬停）。",
        "> 4. **这是当下快照**：改时间重跑本脚本；「未报/CSV 无行」按未做处理，不追问、不把计划当成练过。",
        "> 5. **配重处方**：表内参考处方只是预填值，正式排课前请与速查表当前档位表核对（速查表是唯一事实源）。",
        "",
    ]
    return "\n".join(lines)


def run_self_test() -> None:
    plan = {
        "window_hours": 48, "tolerance_hours": 3, "signal_window_hours": 72,
        "exercises": [
            {"name": "坐姿腿弯举", "en": "Leg Curl", "muscle": "腘绳", "load": "20 kg", "sets_reps": "2×8–10"},
            {"name": "外展", "en": "Hip Abduction", "muscle": "臀中", "load": "25 kg", "sets_reps": "2×12"},
            {"name": "死虫", "muscle": "核心抗伸展"},
            {"name": "面拉", "en": "Face Pull", "muscle": "后三角/上背"},
            {"name": "坐姿腿屈伸", "en": "Leg Extension", "muscle": "股四头"},
            {"name": "腿举", "en": "Leg Press", "muscle": "股四头"},
            {"name": "内收", "muscle": "内收肌"},
        ],
        "last": {
            "坐姿腿弯举": {"time": "2026-03-01T09:30", "rir": 0},   # 09:30 + 48h = 03-03 09:30；RIR0 严 48h
            "外展": {"time": "2026-03-01T15:00", "rir": 2},          # +48h = 03-03 15:00；12:30 时差 2.5h 容差放行
            "面拉": {"time": "2026-03-01T10:00", "signal": "joint"}, # 关节信号硬停
            "腿举": {"time": "2026-03-01T08:00", "rir": 0},          # 股四头 RIR0：腿屈伸虽无自己记录也受同肌群窗约束
            "内收": {"paused": True, "block_reason": "腰感未退"},   # 暂停
        },
    }
    now = dt.datetime.fromisoformat("2026-03-03T12:30")
    rows = compute_windows(plan, now)
    by_key = {r["name"]: r for r in rows}
    # 动作池 7 个全在（含配件外展、内收）
    assert len(rows) == 7
    # RIR 0 严 48h：腿弯举 09:30 才满 48h，12:30 还差? 03-01 09:30 +48h = 03-03 09:30，已过 → 可练
    assert by_key["坐姿腿弯举"]["can_train"] and by_key["坐姿腿弯举"]["status"] == "✅ 可练"

    # 把 now 往前拨到 09:00：腿弯举差 0.5h 但 RIR0 不套容差 → ❌
    rows_early = compute_windows(plan, dt.datetime.fromisoformat("2026-03-03T09:00"))
    b_early = {r["name"]: r for r in rows_early}
    assert not b_early["坐姿腿弯举"]["can_train"] and "不套容差" in b_early["坐姿腿弯举"]["reason"]
    # 外展 15:00 窗，09:00 差 6h → ❌；12:30 差 2.5h 容差 → ✅
    assert b_early["外展"]["status"] == "❌ 窗未到"
    assert by_key["外展"]["status"] == "✅ 可练（容差）"

    # 死虫未练过 → 🆕
    assert by_key["死虫"]["status"] == "🆕 未建档" and by_key["死虫"]["can_train"]
    # 关节信号硬停
    assert by_key["面拉"]["status"] == "❌ 硬停（信号）" and not by_key["面拉"]["can_train"]
    # 同肌群合并窗：腿举 03-01 08:00 RIR0 → 腿屈伸同肌群窗 03-03 08:00，且带 RIR0 严格标记；09:00 应已过 08:00 → 可练
    assert by_key["腿举"]["status"] == "✅ 可练" and by_key["坐姿腿屈伸"]["can_train"]
    # 本动作没练过、但同肌群（股四头）12 小时前刚练 → 不能因为「自己没记录」就算窗开
    rows_morning = compute_windows(plan, dt.datetime.fromisoformat("2026-03-01T20:00"))
    morn = {r["name"]: r for r in rows_morning}
    assert not morn["坐姿腿屈伸"]["can_train"] and morn["坐姿腿屈伸"]["status"] == "❌ 窗未到", morn["坐姿腿屈伸"]
    # 内收暂停
    assert by_key["内收"]["status"] == "⏸ 暂停" and "腰感未退" in by_key["内收"]["reason"]

    # 腰信号 72h：03-01 09:00 + 72h = 03-04 09:00
    plan_w = {
        "exercises": [{"name": "山羊挺身", "muscle": "竖脊"}],
        "last": {"山羊挺身": {"time": "2026-03-01T09:00", "signal": "waist"}},
    }
    w48 = compute_windows(plan_w, dt.datetime.fromisoformat("2026-03-03T09:00"))[0]
    assert not w48["can_train"] and w48["until"].startswith("03-04 09:00") and "72" in w48["reason"]
    w72 = compute_windows(plan_w, dt.datetime.fromisoformat("2026-03-04T09:00"))[0]
    assert w72["can_train"]

    # CSV 自动带出 + CSV 有而 plan 漏列的动作也补进来
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "t.csv"
        p.write_text(
            "date,slot,start_time,exercise,exercise_en,muscle,weight_kg,sets,reps,rir,warmup,note\n"
            "2026-03-02,早,07:45,高位下拉,Lat Pulldown,背阔,30,2,8/7,1/1,0,\n"
            "2026-03-02,早,08:00,高位下拉,Lat Pulldown,背阔,15,1,10,5,1,热身\n"
            "2026-03-01,晚,19:20,外展,Abduction,臀中,25,2,12/12,2/2,0,\n",
            encoding="utf-8",
        )
        cl = last_from_csv(p)
        assert cl["高位下拉"]["time"] == "2026-03-02T07:45" and cl["高位下拉"]["rir"] == 1
        assert cl["外展"]["time"] == "2026-03-01T19:20"
        merged = compute_windows(
            {"exercises": [{"name": "高位下拉", "muscle": "背阔"}], "last": {"高位下拉": {"signal": "muscle_ache"}}},
            dt.datetime.fromisoformat("2026-03-04T12:00"),
            csv_last=cl,
        )
        # CSV 时间被保留（03-02 07:45）；muscle_ache 酸紧信号 → 严 48h 到 03-04 07:45，03-04 12:00 已满 → 可练
        assert len(merged) == 2
        assert merged[0]["can_train"], merged[0]
        assert "外展" in merged[1]["exercise"] and merged[1]["muscle"] == "臀中"

    md = render_markdown(rows, now, 48, 3)
    assert "外展" in md and "配件与主项一视同仁" in md


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="生成「今天能练什么」恢复窗核对表（主项与配件一视同仁）")
    ap.add_argument("--plan", help="窗表计划 JSON（动作池 + last 上次记录）")
    ap.add_argument("--init-plan", help="把示例 plan JSON 写到指定路径后退出")
    ap.add_argument("--force", action="store_true", help="--init-plan 允许覆盖已有文件")
    ap.add_argument("--from-csv", "--csv", dest="from_csv", help="可选：事实训练记录 CSV，自动提取各动作最近非热身读数时刻与最小 RIR")
    ap.add_argument("--now", help="ISO 当前时刻（如 2026-03-03T12:30），默认系统当前时间")
    ap.add_argument("--format", choices=["md", "json"], default="md", help="输出格式，默认 md")
    ap.add_argument("--self-test", action="store_true", help="运行内联自测后退出")
    args = ap.parse_args(argv)

    if args.self_test:
        run_self_test()
        print("self-test ok: window_table.py")
        return 0

    if args.init_plan:
        target = Path(args.init_plan)
        if target.exists() and not args.force:
            print(f"{target} 已存在（不覆盖，加 --force 才覆盖）", file=sys.stderr)
            return 2
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(example_plan(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("wrote", target)
        return 0

    if not args.plan:
        print("请提供 --plan plan.json（或先用 --init-plan ./plan.json 生成模板）", file=sys.stderr)
        return 2
    try:
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        now = dt.datetime.fromisoformat(args.now) if args.now else dt.datetime.now()
        csv_last = last_from_csv(Path(args.from_csv), plan.get("exercises", [])) if args.from_csv else None
    except (OSError, ValueError) as e:
        print(f"读取失败：{e}", file=sys.stderr)
        return 2

    rows = compute_windows(plan, now, csv_last)
    if args.format == "json":
        print(json.dumps({"now": now.isoformat(timespec="minutes"), "rows": rows}, ensure_ascii=False, indent=2))
    else:
        print(render_markdown(rows, now, float(plan.get("window_hours", 48)), float(plan.get("tolerance_hours", 3))), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
