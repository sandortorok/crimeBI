#!/usr/bin/env python3
"""
CrimeBI Demo Video Editor
=========================
Polishes the automated dashboard recording:
- trims the first seconds of setup
- adds a title card
- adds timed scene labels
- adds a small project badge
- applies fade in/out

Usage:
    python scripts/edit_demo.py
    python scripts/edit_demo.py path/to/raw_demo.mp4
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

FFMPEG_DEFAULT = (
    r"C:\Users\mpete\AppData\Local\Microsoft\WinGet\Packages"
    r"\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
    r"\ffmpeg-8.1.1-full_build\bin\ffmpeg.exe"
)
FFPROBE_DEFAULT = FFMPEG_DEFAULT.replace("ffmpeg.exe", "ffprobe.exe")

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "demo_output"
TITLE = OUT_DIR / "_title_card.mp4"
MAIN_PROCESSED = OUT_DIR / "_main_processed.mp4"
CONCAT_LIST = OUT_DIR / "_concat.txt"
OUTPUT = OUT_DIR / "crimeBI_demo_FINAL.mp4"

FONT_BOLD = r"C\:/Windows/Fonts/arialbd.ttf"
FONT_REG = r"C\:/Windows/Fonts/arial.ttf"

TRIM_START_SECONDS = 2.0

SCENES = [
    ("Crime Overview", 18, 58),
    ("Victim & Offender Analytics", 58, 122),
    ("Predictive Analytics", 122, 184),
    ("Demographic Correlation + State Drill-Down", 184, 251),
]


def tool_path(default_path, name):
    if Path(default_path).exists():
        return default_path
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"{name} not found: {default_path}")


FFMPEG = tool_path(FFMPEG_DEFAULT, "ffmpeg")
FFPROBE = tool_path(FFPROBE_DEFAULT, "ffprobe")


def run(cmd, label):
    print(f"\n>> {label} ...", flush=True)
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print("STDOUT:", result.stdout[-1000:])
        print("STDERR:", result.stderr[-3000:])
        sys.exit(result.returncode)
    print("   Done", flush=True)


def ffprobe_duration(path):
    result = subprocess.run(
        [
            FFPROBE,
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=nw=1:nk=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(result.stdout.strip())


def latest_demo_file():
    candidates = [
        p for p in OUT_DIR.glob("crimeBI_demo_*.mp4")
        if p.name != OUTPUT.name and "FINAL" not in p.name and "trimmed" not in p.name
    ]
    if not candidates:
        raise FileNotFoundError("No raw demo videos found in demo_output")
    return max(candidates, key=lambda p: p.stat().st_mtime)


def esc(text):
    return text.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def make_title_card():
    title = esc("USA Crime Intelligence Platform")
    subtitle = esc("FBI NIBRS + US Census Bureau | ETL + Dashboard + Predictive Analytics")
    author = esc("Torok Sandor | JU47BZ | 2026 tavasz")
    stats = esc("13.1M fact rows | 4 reports | scheduled ETL | anomaly detection")

    vf = ",".join([
        (
            "drawtext="
            f"fontfile='{FONT_BOLD}':text='{title}':"
            "fontsize=68:fontcolor=white:"
            "x=(w-text_w)/2:y=(h/2)-135:"
            "shadowcolor=black@0.55:shadowx=2:shadowy=2"
        ),
        (
            "drawtext="
            f"fontfile='{FONT_REG}':text='{subtitle}':"
            "fontsize=30:fontcolor=0xCBD5E1:"
            "x=(w-text_w)/2:y=(h/2)-35"
        ),
        (
            "drawtext="
            f"fontfile='{FONT_REG}':text='{stats}':"
            "fontsize=26:fontcolor=0x60A5FA:"
            "x=(w-text_w)/2:y=(h/2)+25"
        ),
        (
            "drawtext="
            f"fontfile='{FONT_REG}':text='{author}':"
            "fontsize=24:fontcolor=0x94A3B8:"
            "x=(w-text_w)/2:y=(h/2)+88"
        ),
        "fade=t=in:st=0:d=0.8",
        "fade=t=out:st=4.2:d=0.8",
    ])

    cmd = [
        FFMPEG, "-y",
        "-f", "lavfi",
        "-i", "color=c=0x0F172A:size=1920x1080:duration=5:rate=30",
        "-vf", vf,
        "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
        str(TITLE),
    ]
    run(cmd, "Creating title card")


def process_main(input_path, duration):
    effective_duration = max(duration - TRIM_START_SECONDS, 1)
    fade_out_start = max(effective_duration - 2.0, 0)

    label_filters = []
    for name, start, end in SCENES:
        safe = esc(name)
        start = max(start - TRIM_START_SECONDS, 0)
        end = max(end - TRIM_START_SECONDS, start + 1)
        label_filters.append(
            "drawtext="
            f"fontfile='{FONT_BOLD}':text='{safe}':"
            "fontsize=34:fontcolor=white:"
            "x=54:y=h-118:"
            "box=1:boxcolor=0x0F172A@0.78:boxborderw=16:"
            f"enable='between(t,{start:.2f},{end:.2f})'"
        )

    badge = (
        "drawtext="
        f"fontfile='{FONT_REG}':text='{esc('DuckDB | Streamlit | Plotly | ML')}':"
        "fontsize=20:fontcolor=0xCBD5E1:"
        "x=w-text_w-38:y=36:"
        "box=1:boxcolor=0x0F172A@0.62:boxborderw=10"
    )

    vf = ",".join([
        *label_filters,
        badge,
        "fade=t=in:st=0:d=0.6",
        f"fade=t=out:st={fade_out_start:.2f}:d=2",
    ])

    cmd = [
        FFMPEG, "-y",
        "-ss", f"{TRIM_START_SECONDS:.2f}",
        "-i", str(input_path),
        "-vf", vf,
        "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
        str(MAIN_PROCESSED),
    ]
    run(cmd, "Adding labels, badge, trim, and fades")
    return MAIN_PROCESSED


def concat(main_processed):
    CONCAT_LIST.write_text(
        f"file '{TITLE.as_posix()}'\nfile '{main_processed.as_posix()}'\n",
        encoding="utf-8",
    )
    cmd = [
        FFMPEG, "-y",
        "-f", "concat", "-safe", "0",
        "-i", str(CONCAT_LIST),
        "-c", "copy",
        "-movflags", "+faststart",
        str(OUTPUT),
    ]
    run(cmd, "Concatenating title card and main video")


def cleanup():
    for p in (TITLE, MAIN_PROCESSED, CONCAT_LIST):
        try:
            p.unlink()
        except FileNotFoundError:
            pass


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    input_path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else latest_demo_file()
    if not input_path.exists():
        raise FileNotFoundError(input_path)

    duration = ffprobe_duration(input_path)
    print("=" * 58)
    print("  CrimeBI Demo Video Editor")
    print("=" * 58)
    print(f"  Input:    {input_path}")
    print(f"  Duration: {duration:.2f}s")
    print(f"  Output:   {OUTPUT}")

    make_title_card()
    main_processed = process_main(input_path, duration)
    concat(main_processed)
    cleanup()

    size_mb = OUTPUT.stat().st_size / 1_048_576
    final_duration = ffprobe_duration(OUTPUT)
    print("\n" + "=" * 58)
    print("  DONE")
    print(f"  Final video: {OUTPUT}")
    print(f"  Duration:    {final_duration:.2f}s")
    print(f"  Size:        {size_mb:.1f} MB")
    print("=" * 58)


if __name__ == "__main__":
    main()
