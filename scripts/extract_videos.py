#!/usr/bin/env python3
"""
Extract camera videos from a Rerun RRD file.

Simple two-step approach:
  1. Save each frame as a numbered PNG in a temp folder
  2. Use FFmpeg to combine them into an H.264 MP4

Usage:
  py -m rerun server -d variable_vase=static/reruns
  py extract_videos.py variable_vase
  py extract_videos.py high_vase
"""

import os
import sys
import shutil
import subprocess
import math
from datetime import timedelta, datetime
from pathlib import Path

import numpy as np
from PIL import Image
import rerun as rr
from datafusion import col

SERVER_URL = "rerun+http://127.0.0.1:51234"
DATASET_NAME = sys.argv[1] if len(sys.argv) > 1 else "high_vase"
OUTPUT_DIR = Path("static/videos")
TEMP_DIR = Path("_frames_tmp")

CAMERAS = {
    "wrist":  "/sensors/wrist_camera",
    "third1": "/sensors/third_person_camera",
    "third2": "/sensors/third_person_camera_2",
}


def _ts_to_seconds(ts_raw):
    ts_py = ts_raw.as_py() if hasattr(ts_raw, "as_py") else ts_raw
    if isinstance(ts_py, timedelta):
        return ts_py.total_seconds()
    elif isinstance(ts_py, datetime):
        return ts_py.timestamp()
    elif hasattr(ts_py, "timestamp"):
        return ts_py.timestamp()
    else:
        return float(ts_py)


def get_ffmpeg():
    """Find FFmpeg binary."""
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        return get_ffmpeg_exe()
    except ImportError:
        pass
    # Try system ffmpeg
    for name in ["ffmpeg", "ffmpeg.exe"]:
        if shutil.which(name):
            return name
    return None


def extract_frames(ds, entity_path: str, out_dir: Path):
    """
    Extract all frames from a camera entity and save as numbered PNGs.
    Returns (num_frames, width, height, fps).
    """
    buf_col = f"{entity_path}:Image:buffer"
    fmt_col = f"{entity_path}:Image:format"

    df = ds.reader(index="timeline")
    filtered = (
        df.filter(col(buf_col).is_not_null())
        .select("timeline", buf_col, fmt_col)
        .sort("timeline")
    )

    out_dir.mkdir(parents=True, exist_ok=True)

    frame_idx = 0
    first_ts = None
    last_ts = None

    print(f"  Saving frames to {out_dir}/ ...", flush=True)
    for df_batch in filtered.execute_stream():
        batch = df_batch.to_pyarrow()
        for i in range(batch.num_rows):
            buf_val = batch.column(buf_col)[i]
            fmt_val = batch.column(fmt_col)[i]
            ts_val = batch.column("timeline")[i]

            if buf_val is None or len(buf_val) == 0:
                continue
            if fmt_val is None or len(fmt_val) == 0:
                continue

            ts = _ts_to_seconds(ts_val)
            if first_ts is None:
                first_ts = ts
            last_ts = ts

            raw = buf_val[0].as_py()
            fmt = fmt_val[0].as_py()
            w, h = fmt["width"], fmt["height"]
            img = np.array(raw, dtype=np.uint8).reshape((h, w, 3))

            # Save as PNG
            Image.fromarray(img).save(out_dir / f"{frame_idx:06d}.png")
            frame_idx += 1

            if frame_idx % 100 == 0:
                print(f"    ... {frame_idx} frames saved", flush=True)

    if frame_idx == 0:
        print(f"  No frames found!", flush=True)
        return 0, 0, 0, 0

    duration = last_ts - first_ts if last_ts != first_ts else 1.0
    fps = frame_idx / duration

    print(f"  Saved {frame_idx} frames, duration={duration:.2f}s, "
          f"natural fps={fps:.1f}", flush=True)
    return frame_idx, w, h, fps


def frames_to_video(frames_dir: Path, output_path: Path, fps: float, ffmpeg: str):
    """Combine numbered PNGs into an H.264 MP4."""
    # Round fps to integer
    fps_int = max(1, round(fps))

    cmd = [
        ffmpeg, "-y",
        "-framerate", str(fps_int),
        "-i", str(frames_dir / "%06d.png"),
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-an",
        str(output_path),
    ]

    print(f"  FFmpeg: {fps_int} fps -> {output_path}", flush=True)
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  FFmpeg error: {result.stderr[:500]}", flush=True)
        return False

    size_kb = output_path.stat().st_size / 1024
    print(f"  Done: {output_path} ({size_kb:.0f} KB)", flush=True)
    return True


def main():
    ffmpeg = get_ffmpeg()
    if not ffmpeg:
        print("ERROR: FFmpeg not found. Install via: pip install imageio-ffmpeg")
        sys.exit(1)
    print(f"FFmpeg: {ffmpeg}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Optional 2nd arg: camera name (wrist, third1, third2)
    cam_filter = sys.argv[2] if len(sys.argv) > 2 else None
    cameras = {cam_filter: CAMERAS[cam_filter]} if cam_filter else CAMERAS

    print(f"Connecting to {SERVER_URL} ...", flush=True)
    client = rr.catalog.CatalogClient(SERVER_URL)
    ds = client.get_dataset(DATASET_NAME)
    print(f"Dataset: {ds.name}\n", flush=True)

    for cam_name, entity_path in cameras.items():
        video_name = f"{DATASET_NAME}_{cam_name}"
        frames_dir = TEMP_DIR / video_name
        output_path = OUTPUT_DIR / f"{video_name}.mp4"

        print(f"=== {video_name} ===", flush=True)

        # Step 1: Extract frames as PNGs
        num_frames, w, h, fps = extract_frames(ds, entity_path, frames_dir)
        if num_frames == 0:
            continue

        # Step 2: Combine into video
        frames_to_video(frames_dir, output_path, fps, ffmpeg)

        # Clean up temp frames
        print(f"  Cleaning up {frames_dir} ...", flush=True)
        shutil.rmtree(frames_dir, ignore_errors=True)
        print(flush=True)

    # Clean up temp root if empty
    if TEMP_DIR.exists() and not any(TEMP_DIR.iterdir()):
        shutil.rmtree(TEMP_DIR, ignore_errors=True)

    print("All done!", flush=True)


if __name__ == "__main__":
    main()
