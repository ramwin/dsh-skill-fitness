#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成「人体肌肉群示意图」正面 / 背面 SVG（红黄绿恢复窗 + 中文/English/拼音 + 通用组次标签）。

颜色规则（可在 state.json 里按条目覆盖 kind）：
  - 主练（kind="main" 或默认未标协同的部位）：<24 h 红、24–48 h 黄、>48 h 绿；
  - 协同（kind="syn"）：<48 h 黄、>48 h 绿，**永不标红**（防止「我练的是手臂」绕开下拉带来的二头刺激）；
  - 从未记录 / null：绿。
图上只写通用「组×次」参考标签（或小时数），**不写死个人配重 kg**。

用法：
    python3 muscle_map.py --init-state ./muscle-state.json
    python3 muscle_map.py --state ./muscle-state.json --now 2026-03-03T12:00 --out-dir ./out
    python3 muscle_map.py --from-csv ./训练记录.csv --out-dir ./out
    python3 muscle_map.py --self-test
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import re
import sys
import tempfile
from pathlib import Path

TORSO = (
    "M 0,74 C -24,74 -42,82 -54,92 C -72,100 -84,112 -87,126 "
    "C -89,142 -80,150 -70,154 C -64,178 -58,206 -56,232 "
    "C -55,255 -60,275 -66,292 C -60,304 -46,314 -26,320 L -10,322 "
    "L 10,322 L 26,320 C 46,314 60,304 66,292 "
    "C 60,275 55,255 56,232 C 58,206 64,178 70,154 "
    "C 80,150 89,142 87,126 C 84,112 72,100 54,92 "
    "C 42,82 24,74 0,74 Z"
)
ARM_R = (
    "M 64,100 C 80,98 90,110 91,124 C 93,146 95,170 98,194 "
    "C 102,224 106,258 108,292 C 109,306 107,315 101,317 "
    "C 95,318 91,310 91,300 C 90,282 87,256 84,228 "
    "C 80,194 76,164 73,140 C 71,124 69,108 64,100 Z"
)
LEG_R = (
    "M 10,302 C 8,330 12,360 16,388 C 19,406 21,416 21,424 "
    "C 21,438 18,452 16,464 C 14,480 14,496 16,508 "
    "C 17,520 18,528 20,534 L 25,538 C 31,538 33,530 32,520 "
    "C 32,508 36,492 40,478 C 44,462 46,448 46,432 "
    "C 48,412 50,392 54,368 C 58,344 60,322 62,302 "
    "C 50,296 30,292 10,302 Z"
)

TOKEN = re.compile(r"[A-Za-z]|-?\d+(?:\.\d+)?")


def mirror(path: str) -> str:
    """把右半侧路径镜像到左半侧（x → -x）。

    所有路径都是绝对坐标、且坐标成对出现，所以「每条命令里第 0、2、4… 个数」
    就是 x。按这个规则翻转即可。
    """
    toks = TOKEN.findall(path)
    out, i = [], 0
    for tok in toks:
        if tok.isalpha():
            out.append(tok)
            i = 0
            continue
        out.append(("-" + tok) if i % 2 == 0 else tok)
        i += 1
    return " ".join(out)


def bg_shapes(mode: str = "fill") -> str:
    """人体轮廓。

    mode = fill → 浅灰填充本体
    mode = line → 只描边（宽 3；所有轮廓先画、所有填充后画 ⇒ 填充盖掉内半侧，
                  肢体接缝处的内轮廓也被盖住，只剩并集外缘 1.5 px）
    mode = mask → 纯白，供 mask 使用
    """
    attr = {
        "fill": 'fill="#eef1f5"',
        "line": 'fill="none" stroke="#c3ccd7" stroke-width="3" stroke-linejoin="round"',
        "mask": 'fill="#ffffff"',
    }[mode]
    return f"""
  <path d="{TORSO}" {attr}/>
  <ellipse cx="0" cy="40" rx="27" ry="36" {attr}/>
  <path d="{ARM_R}" {attr}/>
  <path d="{mirror(ARM_R)}" {attr}/>
  <path d="{LEG_R}" {attr}/>
  <path d="{mirror(LEG_R)}" {attr}/>
  <ellipse cx="28" cy="542" rx="16" ry="10" {attr}/>
  <ellipse cx="-28" cy="542" rx="16" ry="10" {attr}/>
"""


# ---------------------------------------------------------------- 肌肉形状
# 每个 key → 一组 SVG 元素（人体坐标），左右对称的成对给出
P = {
    "chest": """
  <path d="M 3,122 C 18,113 44,114 62,124 C 69,139 67,157 58,167
           C 41,176 17,170 8,156 C 2,143 2,132 3,122 Z"/>
  <path d="M -3,122 C -18,113 -44,114 -62,124 C -69,139 -67,157 -58,167
           C -41,176 -17,170 -8,156 C -2,143 -2,132 -3,122 Z"/>""",
    "front_delt": """
  <path d="M 58,99 C 76,101 87,113 85,130 C 82,143 70,146 62,139
           C 55,129 54,110 58,99 Z"/>
  <path d="M -58,99 C -76,101 -87,113 -85,130 C -82,143 -70,146 -62,139
           C -55,129 -54,110 -58,99 Z"/>""",
    "lat_delt": """
  <path d="M 82,103 C 94,110 98,126 95,140 C 92,151 83,150 80,141
           C 77,127 78,112 82,103 Z"/>
  <path d="M -82,103 C -94,110 -98,126 -95,140 C -92,151 -83,150 -80,141
           C -77,127 -78,112 -82,103 Z"/>""",
    "biceps": """
  <ellipse cx="85" cy="176" rx="11" ry="30" transform="rotate(6 85 176)"/>
  <ellipse cx="-85" cy="176" rx="11" ry="30" transform="rotate(-6 -85 176)"/>""",
    "forearm": """
  <ellipse cx="99" cy="260" rx="9" ry="31" transform="rotate(6 99 260)"/>
  <ellipse cx="-99" cy="260" rx="9" ry="31" transform="rotate(-6 -99 260)"/>""",
    "abs": """
  <path d="M 5,172 C 16,172 24,177 26,186 L 26,296 C 26,307 19,312 5,312 Z"/>
  <path d="M -5,172 C -16,172 -24,177 -26,186 L -26,296 C -26,307 -19,312 -5,312 Z"/>
  <g stroke="#ffffff" stroke-width="2.2" opacity="0.85">
    <path d="M 5,212 L 26,210"/><path d="M 5,242 L 26,240"/><path d="M 5,272 L 26,270"/>
    <path d="M -5,212 L -26,210"/><path d="M -5,242 L -26,240"/><path d="M -5,272 L -26,270"/>
  </g>""",
    "obliques": """
  <path d="M 30,190 C 46,200 54,226 50,252 C 47,274 37,290 28,296 L 27,268
           C 33,248 34,220 28,198 Z"/>
  <path d="M -30,190 C -46,200 -54,226 -50,252 C -47,274 -37,290 -28,296 L -27,268
           C -33,248 -34,220 -28,198 Z"/>""",
    "quads": """
  <path d="M 20,332 C 38,326 52,336 56,360 C 60,386 54,410 43,424
           C 34,430 24,424 19,410 C 13,390 12,354 20,332 Z"/>
  <path d="M -20,332 C -38,326 -52,336 -56,360 C -60,386 -54,410 -43,424
           C -34,430 -24,424 -19,410 C -13,390 -12,354 -20,332 Z"/>""",
    "adductors": """
  <path d="M 13,330 C 20,340 26,366 27,392 C 27,408 22,418 17,420
           C 13,418 11,404 11,388 C 11,362 11,342 13,330 Z"/>
  <path d="M -13,330 C -20,340 -26,366 -27,392 C -27,408 -22,418 -17,420
           C -13,418 -11,404 -11,388 C -11,362 -11,342 -13,330 Z"/>""",
    # ---------------- 背面 ----------------
    "traps": """
  <path d="M 3,76 L 54,98 C 64,108 60,122 51,130 L 24,170 C 15,180 8,184 3,184 Z"/>
  <path d="M -3,76 L -54,98 C -64,108 -60,122 -51,130 L -24,170 C -15,180 -8,184 -3,184 Z"/>""",
    "rhomboids": """
  <path d="M 5,120 C 23,122 38,132 42,146 C 44,162 36,176 21,180 L 6,181 Z"/>
  <path d="M -5,120 C -23,122 -38,132 -42,146 C -44,162 -36,176 -21,180 L -6,181 Z"/>""",
    "rear_delt": """
  <path d="M 59,99 C 77,101 88,113 86,130 C 83,143 71,146 63,139
           C 56,129 55,110 59,99 Z"/>
  <path d="M -59,99 C -77,101 -88,113 -86,130 C -83,143 -71,146 -63,139
           C -56,129 -55,110 -59,99 Z"/>""",
    "lats": """
  <path d="M 68,148 C 81,162 84,186 75,212 C 65,238 47,262 29,276 L 12,284
           C 8,264 14,236 24,210 C 36,180 52,158 68,148 Z"/>
  <path d="M -68,148 C -81,162 -84,186 -75,212 C -65,238 -47,262 -29,276 L -12,284
           C -8,264 -14,236 -24,210 C -36,180 -52,158 -68,148 Z"/>""",
    "triceps": """
  <ellipse cx="89" cy="180" rx="12" ry="32" transform="rotate(6 89 180)"/>
  <ellipse cx="-89" cy="180" rx="12" ry="32" transform="rotate(-6 -89 180)"/>""",
    "erectors": """
  <path d="M 6,192 C 12,192 18,200 19,214 L 17,288 C 16,300 11,304 6,302 Z"/>
  <path d="M -6,192 C -12,192 -18,200 -19,214 L -17,288 C -16,300 -11,304 -6,302 Z"/>""",
    "glute_med": """
  <path d="M 50,288 C 62,290 70,300 68,312 C 65,323 55,325 48,318
           C 43,308 44,294 50,288 Z"/>
  <path d="M -50,288 C -62,290 -70,300 -68,312 C -65,323 -55,325 -48,318
           C -43,308 -44,294 -50,288 Z"/>""",
    "glute_max": """
  <path d="M 6,298 C 27,294 51,299 61,314 C 68,330 60,348 44,354
           C 28,358 12,350 6,336 Z"/>
  <path d="M -6,298 C -27,294 -51,299 -61,314 C -68,330 -60,348 -44,354
           C -28,358 -12,350 -6,336 Z"/>""",
    "hamstrings": """
  <path d="M 20,354 C 40,350 55,362 57,390 C 58,414 50,436 39,446
           C 27,449 18,440 16,422 C 13,398 14,366 20,354 Z"/>
  <path d="M -20,354 C -40,350 -55,362 -57,390 C -58,414 -50,436 -39,446
           C -27,449 -18,440 -16,422 C -13,398 -14,366 -20,354 Z"/>""",
    "gastroc": """
  <path d="M 20,436 C 32,436 41,448 41,462 C 41,476 33,484 26,481
           C 17,477 14,464 16,450 C 17,440 18,436 20,436 Z"/>
  <path d="M -20,436 C -32,436 -41,448 -41,462 C -41,476 -33,484 -26,481
           C -17,477 -14,464 -16,450 C -17,440 -18,436 -20,436 Z"/>""",
    "soleus": """
  <path d="M 18,486 C 27,487 32,495 31,505 C 30,515 21,517 16,508
           C 12,498 13,489 18,486 Z"/>
  <path d="M -18,486 C -27,487 -32,495 -31,505 C -30,515 -21,517 -16,508
           C -12,498 -13,489 -18,486 Z"/>""",
}

MUSCLES = [
    # ---------------- 正面 front ----------------
    dict(key="chest", num=1, view="front", cn="胸大肌", en="Pectoralis Major",
         py="xiōng dà jī", anchor=(50, 148), side="R", label_y=178,
         rx="推胸 2×8–10", kind="main"),
    dict(key="front_delt", num=2, view="front", cn="三角肌前束", en="Anterior Deltoid",
         py="sān jiǎo jī qián shù", anchor=(80, 116), side="R", label_y=132,
         rx="随推胸（协同）", kind="syn"),
    dict(key="lat_delt", num=3, view="front", cn="三角肌中束", en="Lateral Deltoid",
         py="sān jiǎo jī zhōng shù", anchor=(-94, 132), side="L", label_y=150,
         rx="侧平举 2×12–15", kind="none"),
    dict(key="biceps", num=4, view="front", cn="肱二头肌", en="Biceps Brachii",
         py="gōng èr tóu jī", anchor=(86, 176), side="R", label_y=250,
         rx="随下拉（协同）", kind="syn"),
    dict(key="forearm", num=5, view="front", cn="前臂屈肌群", en="Forearm Flexors",
         py="qián bì qū jī qún", anchor=(-101, 262), side="L", label_y=300,
         rx="握持带到（协同）", kind="syn"),
    dict(key="abs", num=6, view="front", cn="腹直肌", en="Rectus Abdominis",
         py="fù zhí jī", anchor=(-14, 236), side="L", label_y=390,
         rx="反向卷腹/死虫 2×8–10", kind="main"),
    dict(key="obliques", num=7, view="front", cn="腹斜肌", en="External Oblique",
         py="fù xié jī", anchor=(48, 250), side="R", label_y=330,
         rx="帕洛夫推 2×8–10/侧", kind="none"),
    dict(key="quads", num=8, view="front", cn="股四头肌", en="Quadriceps",
         py="gǔ sì tóu jī", anchor=(-34, 380), side="L", label_y=470,
         rx="腿屈伸/腿举 2×8–10", kind="main"),
    dict(key="adductors", num=9, view="front", cn="内收肌群", en="Adductors",
         py="nèi shōu jī qún", anchor=(17, 390), side="R", label_y=430,
         rx="内收 2×8–12", kind="main"),

    # ---------------- 背面 back ----------------
    dict(key="traps", num=10, view="back", cn="斜方肌", en="Trapezius",
         py="xié fāng jī", anchor=(26, 112), side="R", label_y=118,
         rx="随下拉/划船（协同）", kind="syn"),
    dict(key="rhomboids", num=11, view="back", cn="菱形肌", en="Rhomboids",
         py="líng xíng jī", anchor=(-22, 150), side="L", label_y=150,
         rx="划船位 2×10–12", kind="syn"),
    dict(key="rear_delt", num=12, view="back", cn="三角肌后束", en="Posterior Deltoid",
         py="sān jiǎo jī hòu shù", anchor=(86, 124), side="R", label_y=182,
         rx="面拉 2×12–15", kind="main"),
    dict(key="lats", num=13, view="back", cn="背阔肌", en="Latissimus Dorsi",
         py="bèi kuò jī", anchor=(70, 196), side="R", label_y=310,
         rx="高位下拉 2×8–12", kind="main"),
    dict(key="triceps", num=14, view="back", cn="肱三头肌", en="Triceps Brachii",
         py="gōng sān tóu jī", anchor=(90, 184), side="R", label_y=244,
         rx="随推胸（协同）", kind="syn"),
    dict(key="erectors", num=15, view="back", cn="竖脊肌", en="Erector Spinae",
         py="shù jǐ jī", anchor=(-14, 240), side="L", label_y=246,
         rx="山羊挺身 2×8–10", kind="main"),
    dict(key="glute_med", num=16, view="back", cn="臀中肌", en="Gluteus Medius",
         py="tún zhōng jī", anchor=(-62, 306), side="L", label_y=348,
         rx="外展 2×10–15", kind="main"),
    dict(key="glute_max", num=17, view="back", cn="臀大肌", en="Gluteus Maximus",
         py="tún dà jī", anchor=(-32, 330), side="L", label_y=416,
         rx="臀桥 2×10–15", kind="main"),
    dict(key="hamstrings", num=18, view="back", cn="腘绳肌", en="Hamstrings",
         py="guó shéng jī", anchor=(40, 400), side="R", label_y=420,
         rx="腿弯举 2×8–10", kind="main"),
    dict(key="gastroc", num=19, view="back", cn="腓肠肌", en="Gastrocnemius",
         py="féi cháng jī", anchor=(-30, 470), side="L", label_y=500,
         rx="站姿提踵 2×12–15", kind="none"),
    dict(key="soleus", num=20, view="back", cn="比目鱼肌", en="Soleus",
         py="bǐ mù yú jī", anchor=(24, 506), side="R", label_y=520,
         rx="坐姿提踵 2×15–20", kind="none"),
]

COLORS = {
    "red":    ("#d64545", "#a02f2f", "刚练（24 h 内主练）"),
    "yellow": ("#e3b23c", "#a8801f", "恢复中（24–48 h / 协同）"),
    "green":  ("#3fa66b", "#2c7a4e", "可练（48 h 后 / 未练）"),
}

FONT = "PingFang SC, Noto Sans CJK SC, Source Han Sans SC, Microsoft YaHei, sans-serif"

# CSV `muscle` 标准值 → [(图上的肌群 key, 本次刺激角色 main/syn)]
# 主练（main）<24h 红、24–48h 黄、>48h 绿；协同（syn）<48h 黄、永不红。
MUSCLE_TO_TARGETS = {
    "胸": [("chest", "main"), ("front_delt", "syn"), ("triceps", "syn")],
    "背阔": [("lats", "main"), ("biceps", "syn"), ("rhomboids", "syn"), ("forearm", "syn")],
    "中背": [("rhomboids", "main"), ("lats", "syn"), ("biceps", "syn"), ("traps", "syn")],
    "后三角/上背": [("rear_delt", "main"), ("traps", "syn"), ("rhomboids", "syn")],
    "肩中束": [("lat_delt", "main")],
    "三角肌中束": [("lat_delt", "main")],
    "二头": [("biceps", "main")],
    "肱二头肌": [("biceps", "main")],
    "三头": [("triceps", "main")],
    "肱三头肌": [("triceps", "main")],
    "股四头": [("quads", "main")],
    "腘绳": [("hamstrings", "main")],
    "臀中": [("glute_med", "main")],
    "内收肌": [("adductors", "main")],
    "臀大": [("glute_max", "main"), ("hamstrings", "syn")],
    "竖脊": [("erectors", "main")],
    "小腿": [("gastroc", "main"), ("soleus", "syn")],
    "腹直肌": [("abs", "main"), ("obliques", "syn")],
    "核心抗伸展": [("abs", "main")],
    "核心抗旋转": [("obliques", "main")],
}

# `muscle` 列不在上表时，按动作中文名关键字兜底匹配（从上到下首个命中）
EXERCISE_FALLBACK = [
    ("腿弯举", [("hamstrings", "main")]),
    ("腿屈伸", [("quads", "main")]),
    ("腿举", [("quads", "main"), ("glute_max", "syn")]),
    ("推胸", [("chest", "main"), ("front_delt", "syn"), ("triceps", "syn")]),
    ("下拉", [("lats", "main"), ("biceps", "syn"), ("rhomboids", "syn")]),
    ("划船", [("rhomboids", "main"), ("lats", "syn"), ("biceps", "syn"), ("traps", "syn")]),
    ("外展", [("glute_med", "main")]),
    ("内收", [("adductors", "main")]),
    ("面拉", [("rear_delt", "main"), ("traps", "syn"), ("rhomboids", "syn")]),
    ("帕洛夫", [("obliques", "main")]),
    ("山羊挺身", [("erectors", "main")]),
    ("反向卷腹", [("abs", "main")]),
    ("卷腹", [("abs", "main")]),
    ("死虫", [("abs", "main")]),
    ("臀桥", [("glute_max", "main"), ("hamstrings", "syn")]),
    ("提踵", [("gastroc", "main"), ("soleus", "syn")]),
    ("侧平举", [("lat_delt", "main")]),
    ("飞鸟", [("rear_delt", "main")]),
]


def state_of(m: dict, now: dt.datetime, last_map: dict) -> tuple[str, str, str]:
    """返回 (颜色键, 颜色 hex, 说明文字)。

    角色规则：优先用本次记录自带的 kind（"main" / "syn"），否则回落到 MUSCLES 里的默认 kind；
    kind == "none"（平时不单排的部位）一旦有了直接训练记录，按 main 阈值判断。
    协同肌（syn）<48 h 只标黄，**永不标红**。
    """
    entry = last_map.get(m["key"])
    raw_time = None
    kind_override = None
    if isinstance(entry, dict):
        raw_time = entry.get("time")
        kind_override = entry.get("kind")
    if not raw_time:
        return "green", COLORS["green"][0], "未练过"
    when = parse_iso(str(raw_time))
    if when is None:
        return "green", COLORS["green"][0], "未练过"
    hours = max(0.0, (now - when).total_seconds() / 3600.0)
    kind = kind_override if kind_override in ("main", "syn") else m["kind"]
    if kind == "syn":
        color = "yellow" if hours < 48 else "green"
    else:
        if hours < 24:
            color = "red"
        elif hours < 48:
            color = "yellow"
        else:
            color = "green"
    return color, COLORS[color][0], f"{hours:.0f} h 前"


def parse_iso(value: str) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(value.strip().replace(" ", "T", 1))
    except (ValueError, AttributeError):
        return None


def normalize_state(raw: dict) -> tuple[dict, dict]:
    """把宽松的 state.json 归一成 (last_map, rx_overrides)。下划线开头的键是注释/配置，忽略。"""
    last_map: dict[str, dict] = {}
    rx_over: dict[str, str] = {}
    valid_keys = {m["key"] for m in MUSCLES}
    for k, v in (raw or {}).items():
        if k == "_rx" and isinstance(v, dict):
            for rk, rv in v.items():
                if isinstance(rv, str):
                    rx_over[rk] = rv
            continue
        if str(k).startswith("_") or k not in valid_keys:
            continue
        if v is None:
            last_map[k] = {"time": None}
        elif isinstance(v, str):
            last_map[k] = {"time": v}
        elif isinstance(v, (list, tuple)):
            last_map[k] = {
                "time": v[0] if len(v) > 0 else None,
                "source": v[1] if len(v) > 1 else "",
                "kind": v[2] if len(v) > 2 else None,
            }
        elif isinstance(v, dict):
            last_map[k] = {"time": v.get("time"), "source": v.get("source", ""), "kind": v.get("kind")}
    return last_map, rx_over


def last_from_csv(csv_path: Path, mapping: dict | None = None) -> dict:
    """从事实训练记录 CSV 推导每个肌群 key 最近一次被刺激的时刻与角色（跳过热身组和有氧/全身行）。"""
    mapping = mapping or {}
    best: dict[str, dict] = {}
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if (r.get("warmup") or "").strip() == "1":
                continue
            mus = (r.get("muscle") or "").strip()
            if mus in ("有氧", "全身"):
                continue
            d_str = (r.get("date") or "").strip()[:10]
            st = (r.get("start_time") or "").strip()
            iso = None
            if st:
                if re.match(r"^\d{1,2}:\d{2}", st) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d_str):
                    iso = f"{d_str}T{st[:5]}"
                else:
                    iso = st
            elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", d_str):
                hour = {"早": 8, "中": 12, "晚": 19, "夜": 21}.get((r.get("slot") or "").strip(), 12)
                iso = f"{d_str}T{hour:02d}:00"
            when = parse_iso(iso or "")
            if when is None:
                continue

            targets = None
            custom = mapping.get("muscle_map", mapping)
            if isinstance(custom, dict) and mus in custom:
                raw_t = custom[mus]
                targets = [tuple(x) if isinstance(x, (list, tuple)) else (x, "main") for x in raw_t]
            if targets is None and mus in MUSCLE_TO_TARGETS:
                targets = MUSCLE_TO_TARGETS[mus]
            if targets is None:
                ex_name = (r.get("exercise") or "")
                for kw, t in EXERCISE_FALLBACK:
                    if kw in ex_name:
                        targets = t
                        break
            if not targets:
                continue

            ex_label = (r.get("exercise") or mus).strip()
            w_str = (r.get("weight_kg") or "").strip()
            w_part = ("自重 " if w_str in ("", "0", "0.0") else f"{w_str} kg ") if mus else ""
            for mkey, role in targets:
                if mkey not in P:
                    continue
                prev = best.get(mkey)
                if prev is None or when > prev["_dt"]:
                    best[mkey] = {
                        "_dt": when,
                        "time": when.isoformat(timespec="minutes"),
                        "kind": role if role in ("main", "syn") else "main",
                        "source": f"{ex_label}（{'主练' if role == 'main' else '协同'} {w_part}）".strip(),
                    }
    for k in list(best):
        best[k].pop("_dt", None)
    return best


def svg_view(view: str, now: dt.datetime, last_map: dict, rx_over: dict | None = None, show_rx: bool = True) -> str:
    W, H = 860, 700
    CY, CX = 62.0, 430.0
    rx_over = rx_over or {}

    items = [m for m in MUSCLES if m["view"] == view]
    title = "正面 · FRONT" if view == "front" else "背面 · BACK"
    sub = "中文名 + English + 拼音；红 = 24 h 内主练，黄 = 24–48 h 内主练或 48 h 内协同，绿 = 48 h 后或未练。"

    fills = []
    for m in items:
        _, fill, _ = state_of(m, now, last_map)
        fills.append(
            f'<g fill="{fill}" fill-opacity="1" stroke="#ffffff" stroke-opacity="0.95" '
            f'stroke-width="1.6" stroke-linejoin="round">{P[m["key"]]}</g>'
        )

    leaders, labels = [], []
    for m in items:
        _, fill, hours_txt = state_of(m, now, last_map)
        ly = m["label_y"]
        ax, ay = m["anchor"]
        ax += CX
        ay += CY
        if m["side"] == "R":
            bx, tx, anchor, elbow = 574, 588, "start", 554
        else:
            bx, tx, anchor, elbow = 286, 272, "end", 306
        by = ly - 6
        path = f'M {ax},{ay} L {elbow},{by} L {bx - (9 if m["side"] == "R" else -9)},{by}'
        leaders.append(f'<path d="{path}" fill="none" stroke="#a7b1bd" stroke-width="1"/>')
        if m["key"] in rx_over:
            line3 = rx_over[m["key"]]
        else:
            line3 = (m["rx"] if show_rx else hours_txt)
        labels.append(f"""
  <g class="lb">
    <circle cx="{ax}" cy="{ay}" r="2.6" fill="#7b8794"/>
    <circle cx="{bx}" cy="{by}" r="10" fill="{fill}" stroke="#fff" stroke-width="2"/>
    <text x="{bx}" y="{by+4}" text-anchor="middle" font-size="11" font-weight="700"
          fill="#fff">{m["num"]}</text>
    <text x="{tx}" y="{ly}" text-anchor="{anchor}" font-size="13" font-weight="700"
          fill="#1f2933">{html.escape(str(m["cn"]))}</text>
    <text x="{tx}" y="{ly+15}" text-anchor="{anchor}" font-size="9.5"
          fill="#52606d">{html.escape(str(m["en"]))} · {html.escape(str(m["py"]))}</text>
    <text x="{tx}" y="{ly+29}" text-anchor="{anchor}" font-size="10"
          fill="#7b8794">{html.escape(str(line3))}</text>
  </g>""")

    legend = []
    for i, (k, (fill, _s, text)) in enumerate(COLORS.items()):
        x = 40 + i * 260
        legend.append(f"""
  <circle cx="{x}" cy="658" r="7" fill="{fill}"/>
  <text x="{x+14}" y="662" font-size="11.5" fill="#3e4c59">{html.escape(text)}</text>""")

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"
     font-family="{FONT}">
  <defs>
    <mask id="body" maskUnits="userSpaceOnUse" maskContentUnits="userSpaceOnUse"
          x="0" y="0" width="{W}" height="{H}">
      <rect x="0" y="0" width="{W}" height="{H}" fill="#000"/>
      <g transform="translate({CX},{CY})">{bg_shapes("mask")}</g>
    </mask>
  </defs>

  <rect width="{W}" height="{H}" fill="#ffffff"/>
  <text x="24" y="34" font-size="20" font-weight="700" fill="#102a43">人体肌肉群示意图 · {title}</text>
  <text x="24" y="52" font-size="10.5" fill="#7b8794">{html.escape(sub)}</text>

  <!-- 人体轮廓：并集描边 + 填充 -->
  <g transform="translate({CX},{CY})">{bg_shapes("line")}</g>
  <g transform="translate({CX},{CY})">{bg_shapes("fill")}</g>

  <!-- 引线在肌肉下层：穿过身体的那段被肌肉遮住 -->
  <g stroke-linecap="round">{''.join(leaders)}</g>

  <!-- 肌肉：fill-opacity 必须 1，避免透出下层引线 -->
  <g mask="url(#body)">
    <g transform="translate({CX},{CY})">{''.join(fills)}</g>
  </g>

  {''.join(labels)}

  {''.join(legend)}
  <text x="24" y="684" font-size="9.5" fill="#9aa5b1">状态快照 {now.strftime('%Y-%m-%d %H:%M')} · 48 h 是刻度不是门槛（容差与恢复信号优先；协同肌只黄不红）</text>
</svg>
"""


def run_self_test() -> None:
    now = dt.datetime.fromisoformat("2026-03-03T12:00")
    raw_state = {
        "_comment": "test",
        "chest": ["2026-03-03T10:00", "推胸"],                       # 2 h 前主练 → 红
        "quads": {"time": "2026-03-02T20:00", "kind": "main"},       # 16 h 前主练 → 红
        "hamstrings": {"time": "2026-03-01T20:00", "kind": "main"},  # 40 h 前主练 → 黄
        "lats": {"time": "2026-02-28T10:00", "kind": "main"},        # 74 h 前主练 → 绿
        "biceps": {"time": "2026-03-03T10:30", "kind": "syn"},       # 1.5 h 前协同 → 黄（绝不红）
        "front_delt": {"time": "2026-03-03T11:00", "kind": "syn"},   # 1 h 前协同 → 黄
        "lat_delt": {"time": "2026-03-03T11:30", "kind": "syn"},     # 默认 kind=none 的部位用 syn 覆盖 → 黄不红
        "abs": None,                                                # 未练 → 绿
        "_rx": {"chest": "推胸 A & B <C> 测试"},
    }
    lm, rx_over = normalize_state(raw_state)
    assert state_of(MUSCLES[0], now, lm)[0] == "red"
    by_m = {m["key"]: m for m in MUSCLES}
    assert state_of(by_m["hamstrings"], now, lm)[0] == "yellow"
    assert state_of(by_m["lats"], now, lm)[0] == "green"
    assert state_of(by_m["biceps"], now, lm)[0] == "yellow"
    assert state_of(by_m["front_delt"], now, lm)[0] == "yellow"
    assert state_of(by_m["lat_delt"], now, lm)[0] == "yellow", "协同覆盖应优先于 MUSCLES 默认 kind"
    assert state_of(by_m["abs"], now, lm)[0] == "green"

    import xml.etree.ElementTree as ET
    for view in ("front", "back"):
        svg = svg_view(view, now, lm, rx_over)
        root = ET.fromstring(svg)  # 若文本里有裸 < 或 & 未转义，这里直接 ParseError
        assert 'fill-opacity="1"' in svg
        # 确认没有遗留的 SVG 未转义特殊字符文本节点
        ns = {"s": "http://www.w3.org/2000/svg"}
        for t in root.findall(".//s:text", ns):
            assert t.text is not None

    # front SVG 中 chest 色块应为红色、delt 协同应为黄色；抽查 MUSCLES 顺序对应 fill 片段
    front_svg = svg_view("front", now, lm, rx_over)
    front_keys = [m["key"] for m in MUSCLES if m["view"] == "front"]
    front_fills = [seg.split('"', 1)[0] for seg in front_svg.split('<g fill="')[1:1 + len(front_keys)]]
    cmap = dict(zip(front_keys, front_fills))
    assert cmap["chest"] == COLORS["red"][0], cmap
    assert cmap["front_delt"] == COLORS["yellow"][0], cmap
    assert cmap["lat_delt"] == COLORS["yellow"][0], cmap
    assert cmap["abs"] == COLORS["green"][0], cmap

    # CSV 推导：跳过热身和有氧，协同不写红，主练写红
    with tempfile.TemporaryDirectory() as td:
        cp = Path(td) / "train.csv"
        cp.write_text(
            "date,slot,start_time,exercise,exercise_en,muscle,weight_kg,sets,reps,rir,warmup,note\n"
            "2026-03-03,早,10:00,坐姿推胸,Chest Press,胸,20,2,10/9,2/2,0,\n"
            "2026-03-03,早,10:30,坐姿推胸,Chest Press,胸,10,1,10,5,1,热身轻组不应覆盖正式时刻\n"
            "2026-03-03,早,11:00,自行车,Bike,有氧,0,1,未报,,0,有氧不映射肌肉\n",
            encoding="utf-8",
        )
        derived = last_from_csv(cp)
        assert derived["chest"]["time"] == "2026-03-03T10:00" and derived["chest"]["kind"] == "main"
        assert derived["front_delt"]["kind"] == "syn" and derived["triceps"]["kind"] == "syn"
        lm2, _ = normalize_state(derived)
        now2 = dt.datetime.fromisoformat("2026-03-03T11:00")
        assert state_of(by_m["chest"], now2, lm2)[0] == "red"
        assert state_of(by_m["front_delt"], now2, lm2)[0] == "yellow"
        assert state_of(by_m["lats"], now2, lm2)[0] == "green"

        # 全空状态生成也不报错且全绿
        empty_svg = svg_view("back", now, {})
        assert f'<g fill="{COLORS["red"][0]}"' not in empty_svg and f'<g fill="{COLORS["yellow"][0]}"' not in empty_svg
        ET.fromstring(empty_svg)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="生成红黄绿人体肌肉群示意图（正/背面 SVG；中文+English+拼音）")
    ap.add_argument("--state", help="肌群最近刺激 JSON（key → ISO 时间 / [时间,说明] / {time,kind}）")
    ap.add_argument("--from-csv", "--csv", dest="from_csv", help="从事实训练记录 CSV 自动推导各肌群上次刺激时刻与主/协角色")
    ap.add_argument("--map", help="可选 JSON：自定义 CSV muscle → 肌群 key 映射（覆盖默认映射表）")
    ap.add_argument("--now", help="ISO 当前时刻，默认系统当前时间")
    ap.add_argument("--out-dir", default=".", help="输出目录，默认当前目录")
    ap.add_argument("--no-rx", action="store_true", help="标签第三行显示距今天数小时数，而不是通用组×次模板")
    ap.add_argument("--init-state", help="把全 null 的肌群状态模板写到指定路径后退出")
    ap.add_argument("--force", action="store_true", help="--init-state 允许覆盖已有文件")
    ap.add_argument("--self-test", action="store_true", help="运行内联自测后退出")
    args = ap.parse_args(argv)

    if args.self_test:
        run_self_test()
        print("self-test ok: muscle_map.py")
        return 0

    if args.init_state:
        target = Path(args.init_state)
        if target.exists() and not args.force:
            print(f"{target} 已存在（不覆盖，加 --force 才覆盖）", file=sys.stderr)
            return 2
        tpl = {
            "_comment": "键为肌群英文 key；值可填 null、ISO 时刻字符串、[ISO时刻,说明] 或 {time, source, kind: main|syn}。也可选填 _rx 对象覆盖标签第三行文字。",
            **{m["key"]: None for m in MUSCLES},
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(tpl, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("wrote", target)
        return 0

    now = dt.datetime.fromisoformat(args.now) if args.now else dt.datetime.now()
    last_map: dict = {}
    rx_over: dict = {}
    if args.from_csv:
        custom_map = json.loads(Path(args.map).read_text(encoding="utf-8")) if args.map else None
        last_map.update(last_from_csv(Path(args.from_csv), custom_map))
    if args.state:
        st_lm, st_rx = normalize_state(json.loads(Path(args.state).read_text(encoding="utf-8")))
        last_map.update(st_lm)
        rx_over.update(st_rx)
    if not args.from_csv and not args.state:
        print("提示：未提供 --state 或 --from-csv，输出全绿（未练）底图；可用 --init-state 生成状态模板。", file=sys.stderr)

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for view, name in (("front", "肌肉群示意图-正面.svg"), ("back", "肌肉群示意图-背面.svg")):
        (out / name).write_text(svg_view(view, now, last_map, rx_over, show_rx=not args.no_rx), encoding="utf-8")
        print("wrote", out / name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
