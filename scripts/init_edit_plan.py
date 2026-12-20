#!/usr/bin/env python3
"""从 .srt 字幕自动生成「三元素主次 + 手势锚点 + 声音点」分镜模板（init_edit_plan.py）

只读解析本地 .srt 文件，绝不修改或删除原字幕；默认输出到终端，或通过 --out 写入指定新文件（不覆盖已有文件，除非加 --force）。
零第三方依赖，需 Python 3.9+。

用法：
  python3 -IB scripts/init_edit_plan.py --srt ./demo.srt --out ./edit_plan.md
  python3 -IB scripts/init_edit_plan.py --srt ./demo.srt --format json --out ./edit_plan.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

TIME_RE = re.compile(
    r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})"
)


@dataclass
class CueItem:
    index: int
    start_s: float
    end_s: float
    text: str
    lead_element: str
    visual_hint: str
    gesture_anchor: str
    sfx_hint: str


def ts_to_sec(h: str, m: str, s: str, ms: str) -> float:
    return round(int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0, 3)


def fmt_mmss(sec: float) -> str:
    m = int(sec // 60)
    r = sec - m * 60
    return f"{m:02d}:{r:05.2f}"


def infer_role(text: str) -> tuple[str, str, str]:
    """根据口播句语义给出默认三元素主次与声画起手建议（人工或 AI 审片时可细化）。"""
    if any(k in text for k in ("点击", "按钮", "弹窗", "界面", "打开", "输入", "搜索", "步骤", "实操")):
        return (
            "声音排第一（操作演示）",
            "左下圆窗 + 深空界面演示 / 2.5x 大鼠标聚光点击",
            "清脆机械点击声（-8.5 ~ -6.5 dBFS）",
        )
    if any(k in text for k in ("对比", "效果", "成品", "画面", "特效", "转场", "曲线", "数据")):
        return (
            "画面排第一（视觉展示）",
            "左下圆窗 + 无字极简小插画或同维度双屏对比",
            "柔和转场风声 / 轻翻页声（-10 ~ -9 dBFS）",
        )
    if any(k in text for k in ("核心", "关键", "结论", "记住", "第一", "必须", "逻辑", "主角", "别", "误区")):
        return (
            "文案排第一（观点强调）",
            "全屏人像 + 左右安全区超大观点字（卡字头 ±0.15s）",
            "轻翻页或轻点击提示音（-9.5 dBFS）",
        )
    return (
        "人像 × 浮卡协同",
        "全屏人像自然口播（如遇抬手/指向则叠左右安全区极简浮卡）",
        "按需点缀，无新视觉动作不空放音效",
    )


def parse_srt(path: Path) -> list[CueItem]:
    raw = path.read_text(encoding="utf-8-sig")
    blocks = re.split(r"\r?\n\r?\n+", raw.strip())
    items: list[CueItem] = []
    idx = 0
    for blk in blocks:
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if not lines:
            continue
        tm_line_i = None
        for i, ln in enumerate(lines):
            if TIME_RE.search(ln):
                tm_line_i = i
                break
        if tm_line_i is None:
            continue
        m = TIME_RE.search(lines[tm_line_i])
        assert m is not None
        start_s = ts_to_sec(*m.groups()[:4])
        end_s = ts_to_sec(*m.groups()[4:])
        text = " ".join(lines[tm_line_i + 1 :]).strip()
        if not text:
            continue
        idx += 1
        lead, visual, sfx = infer_role(text)
        items.append(
            CueItem(
                index=idx,
                start_s=start_s,
                end_s=end_s,
                text=text,
                lead_element=lead,
                visual_hint=visual,
                gesture_anchor="待抽帧核对抬手/指向秒点",
                sfx_hint=sfx,
            )
        )
    return items


def render_markdown(srt_name: str, items: list[CueItem]) -> str:
    total_s = items[-1].end_s if items else 0.0
    lines = [
        f"# 分镜与三元素主次计划（来源：`{srt_name}`）",
        "",
        f"- **总句数**：{len(items)} 句 · **总时长**：约 `{total_s:.2f}s`",
        "- **剪前锁定提醒**：新 BGM 先出 25 秒人声实混试听；数据曲线/复杂新视觉先出单帧静态图确认，再合整片。",
        "- **人声口袋 EQ 提醒**：暖中频 BGM 建议压至 `-31 ~ -32 dB` 并加 `highpass=f=120,equalizer=f=950:t=q:w=1.1:g=-4`。",
        "",
        "| # | 时间段 | 口播原文 | 三元素主角 | 建议画面 / HyperFrames 动效 | 手势锚点 | 拟音点位 |",
        "|---|---|---|---|---|---|---|",
    ]
    for it in items:
        safe_txt = it.text.replace("|", "\\|")
        lines.append(
            f"| {it.index} | `{fmt_mmss(it.start_s)}–{fmt_mmss(it.end_s)}` | {safe_txt} | {it.lead_element} | {it.visual_hint} | {it.gesture_anchor} | {it.sfx_hint} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="读取 .srt 自动生成三元素主次与手势锚点分镜模板")
    ap.add_argument("--srt", required=True, help="输入 .srt 字幕文件路径")
    ap.add_argument("--format", choices=("md", "json"), default="md", help="输出格式（默认 md）")
    ap.add_argument("--out", help="可选：输出文件路径（默认打印到终端）")
    ap.add_argument("--force", action="store_true", help="允许覆盖已存在的输出文件")
    args = ap.parse_args()

    srt_path = Path(args.srt)
    if not srt_path.is_file():
        print(f"ERROR: 未找到字幕文件: {srt_path}", file=sys.stderr)
        sys.exit(2)

    items = parse_srt(srt_path)
    if not items:
        print("ERROR: 字幕解析结果为空，请检查 .srt 格式。", file=sys.stderr)
        sys.exit(1)

    if args.format == "json":
        content = json.dumps(
            {
                "source_srt": srt_path.name,
                "cue_count": len(items),
                "duration_s": items[-1].end_s,
                "cues": [asdict(it) for it in items],
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n"
    else:
        content = render_markdown(srt_path.name, items)

    if args.out:
        out_path = Path(args.out)
        if out_path.exists() and not args.force:
            print(f"ERROR: 输出文件已存在（如需覆盖请加 --force）: {out_path}", file=sys.stderr)
            sys.exit(2)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")
        print(f"[OK] 已生成分镜计划：{out_path}（共 {len(items)} 句，约 {items[-1].end_s:.2f}s）")
    else:
        sys.stdout.write(content)


if __name__ == "__main__":
    main()
