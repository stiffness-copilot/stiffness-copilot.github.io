"""
Batch process all unprocessed .rrd files.
Starts a Rerun server for each dataset, exports data + 3 videos, then stops the server.

Usage: py batch_export.py
"""
import os
import sys
import subprocess
import time
import signal
from pathlib import Path

DATASETS_TO_PROCESS = [
    "low_peg",
    "low_vase",
    "variable_cabinet",
    "variable_peg",
]

CAMERAS = ["wrist", "third1", "third2"]
SERVER_PORT = 51234
RERUNS_DIR = Path("static/reruns")


def start_server(dataset_name):
    """Start Rerun server for a single dataset. Returns the process."""
    subdir = RERUNS_DIR / dataset_name
    cmd = [sys.executable, "-m", "rerun", "server", "-d", f"{dataset_name}={subdir}"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    # Wait for server to be ready
    for _ in range(30):
        time.sleep(1)
        try:
            import socket
            s = socket.socket()
            s.settimeout(1)
            s.connect(("127.0.0.1", SERVER_PORT))
            s.close()
            print(f"  Server ready on port {SERVER_PORT}", flush=True)
            return proc
        except (ConnectionRefusedError, OSError):
            pass
    print(f"  WARNING: Server may not be ready after 30s", flush=True)
    return proc


def kill_server(proc):
    """Kill the Rerun server process and all rerun child processes."""
    if proc:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    # Also kill any lingering rerun processes
    subprocess.run(
        ["powershell", "-Command",
         "Get-Process | Where-Object { $_.ProcessName -like '*rerun*' } | Stop-Process -Force"],
        capture_output=True
    )
    time.sleep(5)


def export_data(dataset_name):
    """Export force + world JSON data."""
    cmd = [sys.executable, "export_data.py", dataset_name]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    print(result.stdout, flush=True)
    if result.returncode != 0:
        print(f"  ERROR: {result.stderr[:300]}", flush=True)
        return False
    return True


def export_video(dataset_name, camera):
    """Export one camera video."""
    cmd = [sys.executable, "extract_videos.py", dataset_name, camera]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    print(result.stdout, flush=True)
    if result.returncode != 0:
        print(f"  ERROR: {result.stderr[:300]}", flush=True)
        return False
    return True


def main():
    os.chdir(Path(__file__).parent)

    for ds in DATASETS_TO_PROCESS:
        print(f"\n{'='*60}", flush=True)
        print(f"  Processing: {ds}", flush=True)
        print(f"{'='*60}", flush=True)

        # Check if subdirectory exists
        subdir = RERUNS_DIR / ds
        if not (subdir / f"{ds}.rrd").exists():
            print(f"  SKIP: {subdir}/{ds}.rrd not found", flush=True)
            continue

        # Start server
        print(f"\n  Starting Rerun server for {ds} ...", flush=True)
        server_proc = start_server(ds)

        # Export data
        print(f"\n  --- Exporting data ---", flush=True)
        export_data(ds)

        # Export each camera video
        for cam in CAMERAS:
            print(f"\n  --- Exporting video: {cam} ---", flush=True)
            export_video(ds, cam)

        # Kill server
        print(f"\n  Stopping server ...", flush=True)
        kill_server(server_proc)

        print(f"\n  [OK] {ds} complete!", flush=True)

    print(f"\n{'='*60}", flush=True)
    print(f"  All datasets processed!", flush=True)
    print(f"{'='*60}", flush=True)


if __name__ == "__main__":
    main()
