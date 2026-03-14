"""Process one dataset: start server, export data + 3 videos, kill server.
Usage: py process_one.py <dataset_name>
"""
import os, sys, subprocess, time, socket
from pathlib import Path

ds = sys.argv[1]
RERUNS = Path("static/reruns")
PORT = 51234

print(f"=== {ds} ===", flush=True)

# Start server
subdir = RERUNS / ds
print(f"Starting server for {ds} ...", flush=True)
server = subprocess.Popen(
    [sys.executable, "-m", "rerun", "server", "-d", f"{ds}={subdir}"],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
)

# Wait for ready - check dataset is actually loaded, not just port
for attempt in range(60):
    time.sleep(1)
    try:
        import rerun as rr
        client = rr.catalog.CatalogClient("rerun+http://127.0.0.1:51234")
        client.get_dataset(ds)
        print(f"Server ready (dataset '{ds}' loaded)", flush=True)
        break
    except Exception as e:
        if attempt % 5 == 4:
            print(f"  waiting... ({attempt+1}s) {e}", flush=True)

# Export data (skip if already exists)
force_path = f"static/data/{ds}_force.json"
if not os.path.exists(force_path):
    print(f"\n--- Data ---", flush=True)
    os.system(f"{sys.executable} export_data.py {ds}")
else:
    print(f"Data already exists, skipping", flush=True)

# Export videos
for cam in ["wrist", "third1", "third2"]:
    vid_path = f"static/videos/{ds}_{cam}.mp4"
    if not os.path.exists(vid_path):
        print(f"\n--- Video: {cam} ---", flush=True)
        os.system(f"{sys.executable} extract_videos.py {ds} {cam}")
    else:
        print(f"Video {cam} already exists, skipping", flush=True)

# Kill server
print(f"\nStopping server ...", flush=True)
server.terminate()
try: server.wait(timeout=5)
except: server.kill()
print(f"[OK] {ds} done!", flush=True)
