#!/usr/bin/env python3
"""
Export camera videos from a Rerun RRD file via a local Rerun server.

Uses FFmpeg (via imageio-ffmpeg) to produce H.264 MP4 files that are
browser-compatible.  Falls back to OpenCV's mp4v codec if FFmpeg is not
available (NOTE: mp4v files will NOT play in most browsers).

All cameras are exported to the SAME total duration by reading the global
timeline.  For cameras with fewer frames, frames are duplicated
(sample-and-hold) so that every video covers the full recording.

Prerequisites:
  1. pip install imageio-ffmpeg   (for browser-compatible H.264 output)
  2. Start the Rerun server:
       py -m rerun server -d high_vase=static/reruns
  3. Then run this script:
       py export_videos.py
"""

import os
import sys
import subprocess
from datetime import timedelta, datetime
import numpy as np
import rerun as rr
from datafusion import col

SERVER_URL = "rerun+http://127.0.0.1:51234"
DATASET_NAME = sys.argv[1] if len(sys.argv) > 1 else "high_vase"
OUTPUT_DIR = "static/videos"
FPS = 30

# Camera name suffix -> Rerun entity path
CAMERA_SUFFIXES = {
    "wrist": "/sensors/wrist_camera",
    "third1": "/sensors/third_person_camera",
    "third2": "/sensors/third_person_camera_2",
}


def _ts_to_seconds(ts_raw):
    """Convert a Rerun timeline value to float seconds."""
    ts_py = ts_raw.as_py() if hasattr(ts_raw, "as_py") else ts_raw
    if isinstance(ts_py, timedelta):
        return ts_py.total_seconds()
    elif isinstance(ts_py, datetime):
        return ts_py.timestamp()
    elif hasattr(ts_py, "timestamp"):
        return ts_py.timestamp()
    else:
        return float(ts_py)


def _get_ffmpeg_exe():
    """Try to locate FFmpeg binary via imageio-ffmpeg."""
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        return get_ffmpeg_exe()
    except ImportError:
        return None


def get_global_time_range(ds):
    """Get the global t0 and total duration across all camera entities."""
    all_times = []
    for entity_path in CAMERA_SUFFIXES.values():
        buf_col = f"{entity_path}:Image:buffer"
        df = ds.reader(index="timeline")
        filtered = (
            df.filter(col(buf_col).is_not_null())
            .select("timeline")
            .sort("timeline")
        )
        for df_batch in filtered.execute_stream():
            batch = df_batch.to_pyarrow()
            ts_array = batch.column("timeline")
            for i in range(batch.num_rows):
                if ts_array[i] is not None:
                    all_times.append(_ts_to_seconds(ts_array[i]))

    t0 = min(all_times)
    t_end = max(all_times)
    return t0, t_end


def export_camera_aligned(ds, entity_path: str, output_path: str,
                          ffmpeg_exe: str | None, t0: float, total_duration: float):
    """
    Export a camera to video, producing exactly ceil(total_duration * FPS) frames.

    Frames are placed at their correct time position in the global timeline.
    Gaps are filled by repeating the last available frame (sample-and-hold).
    """
    buf_col = f"{entity_path}:Image:buffer"
    fmt_col = f"{entity_path}:Image:format"

    df = ds.reader(index="timeline")
    filtered = (
        df.filter(col(buf_col).is_not_null())
        .select("timeline", buf_col, fmt_col)
        .sort("timeline")
    )

    # Read all frames with their timestamps
    frames = []  # list of (relative_time, numpy_image)
    width = height = None

    print(f"  Reading frames from {entity_path} ...", flush=True)
    for df_batch in filtered.execute_stream():
        batch = df_batch.to_pyarrow()
        ts_array = batch.column("timeline")
        buf_array = batch.column(buf_col)
        fmt_array = batch.column(fmt_col)

        for i in range(batch.num_rows):
            if buf_array[i] is None or len(buf_array[i]) == 0:
                continue
            if fmt_array[i] is None or len(fmt_array[i]) == 0:
                continue

            ts = _ts_to_seconds(ts_array[i])
            rel_t = ts - t0

            raw = buf_array[i][0].as_py()
            fmt = fmt_array[i][0].as_py()
            w, h = fmt["width"], fmt["height"]
            img = np.array(raw, dtype=np.uint8).reshape((h, w, 3))

            if width is None:
                width, height = w, h

            frames.append((rel_t, img))

    if not frames:
        print(f"  No frames found for {entity_path}", flush=True)
        return 0

    print(f"  Got {len(frames)} source frames, {frames[0][0]:.3f}s - {frames[-1][0]:.3f}s", flush=True)

    # Generate output frames at constant FPS over the full duration
    total_output_frames = int(total_duration * FPS) + 1

    # Open encoder
    proc = None
    cv_writer = None

    if ffmpeg_exe:
        cmd = [
            ffmpeg_exe, "-y",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-s", f"{width}x{height}",
            "-pix_fmt", "rgb24",
            "-r", str(FPS),
            "-i", "-",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "23",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            "-an",
            output_path,
        ]
        proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        print(f"  [H.264/FFmpeg] {width}x{height} @ {FPS} fps, {total_output_frames} frames -> {output_path}", flush=True)
    else:
        import cv2
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        cv_writer = cv2.VideoWriter(output_path, fourcc, FPS, (width, height))
        print(f"  [mp4v/OpenCV] {width}x{height} @ {FPS} fps -> {output_path}", flush=True)

    # Sample-and-hold: for each output frame time, find the latest source frame
    src_idx = 0
    for out_i in range(total_output_frames):
        out_t = out_i / FPS

        # Advance src_idx to the latest frame at or before out_t
        while src_idx + 1 < len(frames) and frames[src_idx + 1][0] <= out_t:
            src_idx += 1

        img = frames[src_idx][1]

        if proc is not None:
            proc.stdin.write(img.tobytes())
        elif cv_writer is not None:
            import cv2
            proc.stdin.write(cv2.cvtColor(img, cv2.COLOR_RGB2BGR))

        if (out_i + 1) % 200 == 0:
            print(f"  ... {out_i + 1}/{total_output_frames} output frames", flush=True)

    # Finalize
    if proc is not None:
        proc.stdin.close()
        proc.wait()
    if cv_writer is not None:
        cv_writer.release()

    print(f"  Done: {total_output_frames} output frames ({total_duration:.3f}s) -> {output_path}", flush=True)
    return total_output_frames


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    ffmpeg_exe = _get_ffmpeg_exe()
    if ffmpeg_exe:
        print(f"Using FFmpeg: {ffmpeg_exe}")
    else:
        print("WARNING: FFmpeg not found (pip install imageio-ffmpeg).")
        print("         Videos will use mp4v codec which does NOT play in browsers.\n")

    print(f"Connecting to Rerun server at {SERVER_URL} ...", flush=True)
    client = rr.catalog.CatalogClient(SERVER_URL)
    ds = client.get_dataset(DATASET_NAME)
    print(f"Dataset: {ds.name}", flush=True)

    # Get global timeline
    print("\nComputing global time range across all cameras ...", flush=True)
    t0, t_end = get_global_time_range(ds)
    total_duration = t_end - t0
    print(f"  t0={t0:.3f}s, t_end={t_end:.3f}s, duration={total_duration:.3f}s", flush=True)

    for suffix, entity_path in CAMERA_SUFFIXES.items():
        name = f"{DATASET_NAME}_{suffix}"
        output_path = os.path.join(OUTPUT_DIR, f"{name}.mp4")
        print(f"\nExporting {name} ...", flush=True)
        export_camera_aligned(ds, entity_path, output_path, ffmpeg_exe,
                              t0, total_duration)

    print("\nAll videos exported with aligned durations!", flush=True)


if __name__ == "__main__":
    main()
