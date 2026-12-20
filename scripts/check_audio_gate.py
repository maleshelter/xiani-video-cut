#!/usr/bin/env python3
"""交片前音频防呆门禁检查（check_audio_gate.py · 开源只读版）

纯本地零第三方依赖（仅调用系统 PATH 中的 ffmpeg / ffprobe），专治四类高频音频翻车：
1. 静音断档 / 演示段音量骤降（低于全片中位响度 >= 10 dB 且持续 >= 2 秒）
2. 短 BGM 机械卡碟循环（低频 55–220Hz 包络周期自相关检测，及校验 --bgm 源曲时长）
3. 响度削波（True Peak > -0.3 dBFS）
4. 全片动态过平 / 无情绪起伏（主段 1 秒响度极差 < 4.8 dB 且标准差 < 1.5 dB）

用法：
  python3 -IB scripts/check_audio_gate.py <视频或音频路径> [--bgm <源BGM路径>] [--strict-dynamics] [--json]
"""

from __future__ import annotations

import argparse
import array
import json
import math
import shutil
import statistics
import subprocess
import sys
import tempfile
import wave
from pathlib import Path


def resolve_bin(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(
        f"未在 PATH 中找到 {name}，请先安装 ffmpeg（例如 macOS 运行 brew install ffmpeg）。"
    )


def run_ffmpeg(ffmpeg_bin: str, args: list[str]) -> None:
    r = subprocess.run([ffmpeg_bin, "-y"] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg 执行失败: {r.stderr.decode(errors='ignore')[-300:]}")


def read_mono_wav(wav_path: Path) -> tuple[int, list[float]]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    arr = array.array("h")
    arr.frombytes(raw)
    return sr, [x / 32768.0 for x in arr]


def probe_duration(ffprobe_bin: str, path: Path) -> float:
    r = subprocess.run(
        [
            ffprobe_bin,
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=nk=1:nw=1",
            str(path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        return float(r.stdout.decode().strip())
    except Exception:
        return 0.0


def sec_rms_db(samples: list[float], sr: int) -> tuple[float, list[tuple[int, float]]]:
    dur = len(samples) / sr
    out: list[tuple[int, float]] = []
    for sec in range(int(math.floor(dur))):
        seg = samples[sec * sr : (sec + 1) * sr]
        if not seg:
            break
        rms = math.sqrt(sum(x * x for x in seg) / len(seg))
        out.append((sec, round(20.0 * math.log10(max(rms, 1e-9)), 2)))
    return dur, out


def detect_lowband_loops(samples: list[float], sr: int) -> list[dict[str, object]]:
    """对 55–220Hz 低频包络做 1.8s–4.0s 周期自相关，抓出短 BGM 机械卡碟循环。"""
    hop = int(sr * 0.05)  # 20 Hz
    env: list[float] = []
    for i in range(0, len(samples) - hop, hop):
        seg = samples[i : i + hop]
        env.append(math.sqrt(sum(x * x for x in seg) / len(seg)))
    fps = 20
    n = len(env)
    findings: list[dict[str, object]] = []
    for win_s in range(0, max(1, int(n / fps) - 6)):
        a = win_s * fps
        b = min(n, (win_s + 9) * fps)
        sub = env[a:b]
        if len(sub) < fps * 6:
            continue
        mean_v = sum(sub) / len(sub)
        if mean_v < 0.004:
            continue
        c = [x - mean_v for x in sub]
        best_lag, best_corr = None, 0.0
        for lag in range(int(1.8 * fps), min(int(4.0 * fps), len(sub) // 2)):
            m = len(sub) - lag
            if m < lag:
                continue
            x1, x2 = c[:m], c[lag : lag + m]
            d1 = math.sqrt(sum(v * v for v in x1))
            d2 = math.sqrt(sum(v * v for v in x2))
            if d1 < 1e-6 or d2 < 1e-6:
                continue
            corr = sum(u * v for u, v in zip(x1, x2)) / (d1 * d2)
            if corr > best_corr:
                best_corr, best_lag = corr, lag
        if best_lag and best_corr >= 0.72:
            lag2 = best_lag * 2
            corr2 = 0.0
            if lag2 < len(sub) - fps:
                m2 = len(sub) - lag2
                x1, x2 = c[:m2], c[lag2 : lag2 + m2]
                d1 = math.sqrt(sum(v * v for v in x1))
                d2 = math.sqrt(sum(v * v for v in x2))
                if d1 > 1e-6 and d2 > 1e-6:
                    corr2 = sum(u * v for u, v in zip(x1, x2)) / (d1 * d2)
            if corr2 >= 0.55 or best_corr >= 0.80:
                findings.append({
                    "window": f"{win_s}s-{min(int(n / fps), win_s + 9)}s",
                    "period_s": round(best_lag / fps, 2),
                    "corr_1x": round(best_corr, 3),
                    "corr_2x": round(corr2, 3),
                })
    dedup: list[dict[str, object]] = []
    for f in findings:
        if not dedup or abs(float(f["period_s"]) - float(dedup[-1]["period_s"])) > 0.3:
            dedup.append(f)
        elif float(f["corr_1x"]) > float(dedup[-1]["corr_1x"]):
            dedup[-1] = f
    return dedup


def main() -> None:
    ap = argparse.ArgumentParser(description="交片前音频防呆门禁检查（只读）")
    ap.add_argument("media", help="待检视频或音频文件路径")
    ap.add_argument("--bgm", help="可选：源 BGM 文件路径（核查源曲时长是否过短易循环）")
    ap.add_argument("--drop-db", type=float, default=10.0, help="低于全片中位响度多少 dB 判为断档（默认 10）")
    ap.add_argument("--strict-dynamics", action="store_true", help="将音轨动态过平升级为 FAIL 拦截（退出码 1）")
    ap.add_argument("--json", action="store_true", help="输出 JSON 格式结果")
    args = ap.parse_args()

    src = Path(args.media)
    if not src.is_file():
        print(f"ERROR: 未找到待检文件: {src}", file=sys.stderr)
        sys.exit(2)

    ffmpeg_bin = resolve_bin("ffmpeg")
    ffprobe_bin = resolve_bin("ffprobe")

    with tempfile.TemporaryDirectory() as td:
        full_wav = Path(td) / "full.wav"
        low_wav = Path(td) / "low.wav"
        run_ffmpeg(ffmpeg_bin, ["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-f", "wav", str(full_wav)])
        run_ffmpeg(
            ffmpeg_bin,
            [
                "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
                "-af", "highpass=f=55,lowpass=f=220", "-f", "wav", str(low_wav),
            ],
        )
        sr, samples = read_mono_wav(full_wav)
        sr_l, low_samples = read_mono_wav(low_wav)

    dur, rms_list = sec_rms_db(samples, sr)
    peak = max((abs(x) for x in samples), default=0.0)
    peak_db = round(20.0 * math.log10(max(peak, 1e-9)), 2)

    body_rms = [x for x in rms_list if x[0] < max(1, int(dur) - 2)]
    med_db = statistics.median([db for _, db in body_rms]) if body_rms else -20.0
    drop_thresh = min(med_db - args.drop_db, -28.0)

    low_secs = [s for s, db in body_rms if db < drop_thresh]
    drop_runs: list[str] = []
    run: list[int] = []
    for s in low_secs:
        if not run or s == run[-1] + 1:
            run.append(s)
        else:
            if len(run) >= 2:
                drop_runs.append(f"{run[0]}s-{run[-1] + 1}s")
            run = [s]
    if len(run) >= 2:
        drop_runs.append(f"{run[0]}s-{run[-1] + 1}s")

    loops = detect_lowband_loops(low_samples, sr_l)

    issues: list[str] = []
    if drop_runs:
        issues.append(
            f"疑似静音/BGM断档区间：{', '.join(drop_runs)}（低于阈值 {round(drop_thresh, 1)} dBFS，全片中位 {round(med_db, 1)} dBFS）"
        )
    for lp in loops:
        issues.append(
            f"疑似短BGM卡碟循环：窗口 {lp['window']} 低频呈 {lp['period_s']}s 周期重复（1x={lp['corr_1x']}，2x={lp['corr_2x']}）"
        )
    if args.bgm:
        bp = Path(args.bgm)
        if bp.is_file():
            bdur = probe_duration(ffprobe_bin, bp)
            if 0 < bdur < dur * 0.75:
                issues.append(f"源BGM过短（{bdur:.1f}s < 成片 {dur:.1f}s），易出现明显循环感，建议换完整长曲")
    if peak_db > -0.3:
        issues.append(f"峰值逼近削波：{peak_db} dBFS（建议 <= -1.0 dBFS）")

    warnings: list[str] = []
    core_dbs = [db for _, db in rms_list[1:-1]] if len(rms_list) > 4 else [db for _, db in rms_list]
    core_range_db = round((max(core_dbs) - min(core_dbs)), 2) if core_dbs else 0.0
    core_stdev_db = round(statistics.pstdev(core_dbs), 2) if len(core_dbs) >= 2 else 0.0
    if dur >= 8.0 and core_range_db < 4.8 and core_stdev_db < 1.5:
        flat_msg = (
            f"疑似音轨动态过平（主段 1s 响度极差 {core_range_db} dB < 4.8 dB，标准差 {core_stdev_db} dB < 1.5 dB），"
            "建议核查配乐是否有律动感与情绪起伏"
        )
        if args.strict_dynamics:
            issues.append(flat_msg)
        else:
            warnings.append(flat_msg)

    status = "FAIL" if issues else ("WARN" if warnings else "PASS")
    res = {
        "file": src.name,
        "duration_s": round(dur, 2),
        "median_rms_dbfs": round(med_db, 2),
        "peak_dbfs": peak_db,
        "core_range_db": core_range_db,
        "core_stdev_db": core_stdev_db,
        "status": status,
        "issues": issues,
        "warnings": warnings,
    }
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(
            f"[{res['status']}] {src.name} ({res['duration_s']}s, median={res['median_rms_dbfs']} dBFS, "
            f"peak={peak_db} dBFS, dyn={core_range_db} dB/sd={core_stdev_db})"
        )
        for it in issues:
            print(f"  ❌ {it}")
        for w in warnings:
            print(f"  ⚠️ {w}")
        if not issues and not warnings:
            print("  ✅ 无音量骤降断档、无低频卡碟循环、无削波、动态起伏正常（交付前仍请亲耳实听完整音轨）")
    sys.exit(1 if issues else 0)


if __name__ == "__main__":
    main()
