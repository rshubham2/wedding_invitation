#!/usr/bin/env python3
"""Extract frames from opening.mp4 (or any video) as PNG.

PNG keeps the decoded video pixels with no extra compression loss
(same sharpness/detail as that frame in the video; the video itself
was already compressed when it was encoded).

Examples:
  # One PNG per second into a folder (includes the last frame)
  python3 scripts/extract_opening_frame.py --every-sec

  # Last frame only
  python3 scripts/extract_opening_frame.py --last

  # Single time / index
  python3 scripts/extract_opening_frame.py --time 10
  python3 scripts/extract_opening_frame.py --frame 240

  # Other video
  python3 scripts/extract_opening_frame.py --video path/to/film.mp4 --every-sec
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import cv2

THEME = Path(__file__).resolve().parents[1] / "assets" / "themes" / "kanjivaram"
DEFAULT_VIDEO = THEME / "opening.mp4"


def parse_time(value: str) -> float:
    """Parse seconds, or HH:MM:SS / MM:SS / SS.mmm."""
    value = value.strip()
    if re.fullmatch(r"\d+(\.\d+)?", value):
        return float(value)
    parts = value.split(":")
    if not 1 <= len(parts) <= 3 or not all(parts):
        raise argparse.ArgumentTypeError(f"bad time: {value!r}")
    try:
        nums = [float(p) for p in parts]
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"bad time: {value!r}") from e
    while len(nums) < 3:
        nums.insert(0, 0.0)
    h, m, s = nums
    return h * 3600 + m * 60 + s


def stamp(seconds: float) -> str:
    total = max(0, int(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}-{m:02d}-{s:02d}"


def open_video(path: Path) -> cv2.VideoCapture:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise SystemExit(f"cannot open video: {path}")
    return cap


def frame_count(cap: cv2.VideoCapture) -> int:
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    return max(n, 0)


def fps_of(cap: cv2.VideoCapture) -> float:
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
    return fps if fps > 1e-3 else 24.0


def duration_s(cap: cv2.VideoCapture) -> float:
    total = frame_count(cap)
    fps = fps_of(cap)
    if total > 0:
        return total / fps
    ms = float(cap.get(cv2.CAP_PROP_POS_MSEC) or 0)
    return max(ms / 1000.0, 0.0)


def read_frame_at_index(cap: cv2.VideoCapture, index: int):
    total = frame_count(cap)
    if total:
        index = max(0, min(index, total - 1))
    cap.set(cv2.CAP_PROP_POS_FRAMES, index)
    ok, frame = cap.read()
    if not ok or frame is None:
        raise SystemExit(f"failed to read frame index {index}")
    pos = int(cap.get(cv2.CAP_PROP_POS_FRAMES) or index + 1) - 1
    time_s = pos / fps_of(cap)
    return frame, pos, time_s


def read_frame_at_time(cap: cv2.VideoCapture, seconds: float):
    fps = fps_of(cap)
    total = frame_count(cap)
    index = int(round(seconds * fps))
    if total:
        index = max(0, min(index, total - 1))
    return read_frame_at_index(cap, index)


def read_last_frame(cap: cv2.VideoCapture):
    total = frame_count(cap)
    if total > 0:
        return read_frame_at_index(cap, total - 1)
    last = None
    idx = -1
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        last = frame
        idx += 1
    if last is None:
        raise SystemExit("video has no frames")
    return last, idx, idx / fps_of(cap)


def save_png(path: Path, frame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # PNG = lossless for the decoded RGB/BGR pixels (no quality drop beyond the video codec).
    if not cv2.imwrite(str(path), frame, [cv2.IMWRITE_PNG_COMPRESSION, 3]):
        raise SystemExit(f"failed to write: {path}")


def extract_every_second(cap: cv2.VideoCapture, video: Path, out_dir: Path, step: float) -> list[Path]:
    """Save one frame at 0s, step, 2*step, … and always include the true last frame."""
    fps = fps_of(cap)
    total = frame_count(cap)
    if total <= 0:
        raise SystemExit("video reports no frames")
    dur = (total - 1) / fps
    times = []
    t = 0.0
    while t <= dur + 1e-6:
        times.append(t)
        t += step
    # Always keep the exact last frame (what you want for opening-last).
    last_t = (total - 1) / fps
    if not times or abs(times[-1] - last_t) > 1e-3:
        times.append(last_t)

    saved: list[Path] = []
    seen_idx: set[int] = set()
    out_dir.mkdir(parents=True, exist_ok=True)
    for sec in times:
        frame, idx, time_s = read_frame_at_time(cap, sec)
        if idx in seen_idx:
            continue
        seen_idx.add(idx)
        name = f"{video.stem}_{stamp(time_s)}.png"
        # Disambiguate if two times round to the same stamp.
        out = out_dir / name
        if out.exists() and idx == total - 1:
            out = out_dir / f"{video.stem}_{stamp(time_s)}_last.png"
        save_png(out, frame)
        saved.append(out)
        print(f"  frame {idx:4d} @ {time_s:6.3f}s → {out.name}")
    return saved


def default_out_name(video: Path, time_s: float) -> Path:
    return video.with_name(f"{video.stem}_{stamp(time_s)}.png")


def main() -> int:
    p = argparse.ArgumentParser(
        description="Extract frame(s) from opening.mp4 as PNG (lossless vs decoded video)."
    )
    p.add_argument(
        "--video",
        type=Path,
        default=DEFAULT_VIDEO,
        help=f"source video (default: {DEFAULT_VIDEO})",
    )
    g = p.add_mutually_exclusive_group()
    g.add_argument("--last", action="store_true", help="extract only the last frame")
    g.add_argument("--time", type=parse_time, metavar="SEC|HH:MM:SS", help="single time position")
    g.add_argument("--frame", type=int, metavar="N", help="0-based frame index")
    g.add_argument(
        "--every-sec",
        nargs="?",
        const=1.0,
        type=float,
        metavar="SEC",
        help="save one frame every SEC seconds into a folder (default: 1). Always includes last frame.",
    )
    p.add_argument(
        "--out",
        type=Path,
        help="output PNG path (single-frame modes) or folder (--every-sec)",
    )
    args = p.parse_args()

    video = args.video.expanduser().resolve()
    if not video.is_file():
        raise SystemExit(f"video not found: {video}")

    cap = open_video(video)
    try:
        if args.every_sec is not None:
            step = args.every_sec
            if step <= 0:
                raise SystemExit("--every-sec must be > 0")
            out_dir = (
                args.out.expanduser().resolve()
                if args.out
                else video.parent / f"{video.stem}_frames"
            )
            print(f"video : {video}")
            print(f"every : {step}s → {out_dir}")
            print("note  : PNG = same pixels as the decoded video frame (no extra quality loss)")
            saved = extract_every_second(cap, video, out_dir, step)
            print(f"saved : {len(saved)} PNGs in {out_dir}")
            print(f"last  : {saved[-1]}")
            return 0

        if args.frame is not None:
            frame, idx, time_s = read_frame_at_index(cap, args.frame)
        elif args.time is not None:
            frame, idx, time_s = read_frame_at_time(cap, args.time)
        else:
            # default: last frame
            frame, idx, time_s = read_last_frame(cap)
    finally:
        cap.release()

    out = args.out.expanduser().resolve() if args.out else default_out_name(video, time_s)
    save_png(out, frame)
    h, w = frame.shape[:2]
    print(f"video : {video}")
    print(f"frame : {idx} @ {time_s:.3f}s ({w}x{h})")
    print(f"saved : {out}")
    print("note  : PNG = same pixels as the decoded video frame (no extra quality loss)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
