#!/usr/bin/env python3
"""
Export force and 3D world data from a Rerun RRD file via a local Rerun server.

Prerequisites:
  1. Start the Rerun server:
       py -m rerun server -d high_vase=static/reruns
  2. Then run this script:
       py export_data.py

Outputs (placed in static/data/):
  - high_vase_force.json – [{t, fx, fy, fz}, ...]
  - high_vase_world.json – [{t, tx,ty,tz, qx,qy,qz,qw, sx,sy,sz, verts}, ...]
"""

import os
import sys
import json
from datetime import timedelta, datetime
import rerun as rr
from datafusion import col

SERVER_URL = "rerun+http://127.0.0.1:51234"
DATASET_NAME = sys.argv[1] if len(sys.argv) > 1 else "high_vase"
OUTPUT_DIR = "static/data"

FORCE_ENTITIES = {
    "fx": "/force/x",
    "fy": "/force/y",
    "fz": "/force/z",
}

# Stiffness ellipsoid columns (from the Rerun schema)
ELLIPSOID_COLS = {
    "half_sizes": "/world/stiffness_ellipsoid:Ellipsoids3D:half_sizes",
    "translation": "/world/stiffness_ellipsoid:Transform3D:translation",
    "quaternion": "/world/stiffness_ellipsoid:Transform3D:quaternion",
}

# Wrist image plane columns
IMAGE_PLANE_COLS = {
    "vertex_positions": "/world/wrist_image_plane:Mesh3D:vertex_positions",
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


def _scalar_col(entity_path: str) -> str:
    return f"{entity_path}:Scalars:scalars"


def _extract_scalar_series(ds, entities: dict[str, str]) -> list[dict]:
    """Extract multiple scalar entities, aligned on timeline."""
    frames: dict = {}

    for key, entity_path in entities.items():
        sc = _scalar_col(entity_path)
        print(f"  Reading column: {sc}", flush=True)

        df = ds.reader(index="timeline")
        filtered = (
            df.filter(col(sc).is_not_null())
            .select("timeline", sc)
            .sort("timeline")
        )

        for df_batch in filtered.execute_stream():
            batch = df_batch.to_pyarrow()
            ts_array = batch.column("timeline")
            val_array = batch.column(sc)

            for i in range(batch.num_rows):
                if ts_array[i] is None or val_array[i] is None:
                    continue

                ts_sec = _ts_to_seconds(ts_array[i])

                val_raw = val_array[i]
                if hasattr(val_raw, "__len__") and len(val_raw) > 0:
                    val = val_raw[0]
                    val = val.as_py() if hasattr(val, "as_py") else float(val)
                elif hasattr(val_raw, "as_py"):
                    val = val_raw.as_py()
                else:
                    val = float(val_raw)

                if ts_sec not in frames:
                    frames[ts_sec] = {}
                frames[ts_sec][key] = float(val)

    sorted_ts = sorted(frames.keys())
    if not sorted_ts:
        return []

    t0 = sorted_ts[0]
    result = []
    for ts in sorted_ts:
        entry = frames[ts]
        if all(k in entry for k in entities):
            entry["t"] = round(ts - t0, 4)
            result.append(entry)

    print(f"  Extracted {len(result)} complete samples", flush=True)
    return result


def _pyarrow_to_py(val):
    """Recursively convert a pyarrow value to plain Python."""
    if val is None:
        return None
    if hasattr(val, "as_py"):
        return val.as_py()
    return val


def _extract_image_plane_data(ds) -> list[tuple[float, list]]:
    """Extract wrist image plane vertex_positions as a separate time series."""
    vp_col = IMAGE_PLANE_COLS["vertex_positions"]
    print(f"  Reading image plane: {vp_col}", flush=True)

    df = ds.reader(index="timeline")
    filtered = (
        df.filter(col(vp_col).is_not_null())
        .select("timeline", vp_col)
        .sort("timeline")
    )

    results = []  # list of (ts_sec, verts)
    for df_batch in filtered.execute_stream():
        batch = df_batch.to_pyarrow()
        ts_array = batch.column("timeline")
        vp_array = batch.column(vp_col)

        for i in range(batch.num_rows):
            if ts_array[i] is None or vp_array[i] is None:
                continue

            ts_sec = _ts_to_seconds(ts_array[i])
            vp = _pyarrow_to_py(vp_array[i])

            if vp is not None and isinstance(vp, list) and len(vp) > 0:
                verts = []
                for v in vp:
                    if isinstance(v, (list, tuple)) and len(v) >= 3:
                        verts.append([
                            round(float(v[0]), 5),
                            round(float(v[1]), 5),
                            round(float(v[2]), 5),
                        ])
                if verts:
                    results.append((ts_sec, verts))

    print(f"  Found {len(results)} image plane samples", flush=True)
    return results


def _extract_world_data(ds) -> list[dict]:
    """
    Extract stiffness_ellipsoid (transform + half_sizes)
    and wrist_image_plane (vertex_positions) per timestep.

    The two entities log at different cadences, so we query them
    separately and merge by nearest timestamp.
    """
    # --- 1) Query ellipsoid data ---
    ellipsoid_cols = list(ELLIPSOID_COLS.values())
    anchor_col = ELLIPSOID_COLS["translation"]
    select_cols = ["timeline"] + ellipsoid_cols
    print(f"  Reading ellipsoid columns ...", flush=True)

    df = ds.reader(index="timeline")
    filtered = (
        df.filter(col(anchor_col).is_not_null())
        .select(*select_cols)
        .sort("timeline")
    )

    frames = []
    t0 = None

    for df_batch in filtered.execute_stream():
        batch = df_batch.to_pyarrow()
        ts_array = batch.column("timeline")

        for i in range(batch.num_rows):
            if ts_array[i] is None:
                continue

            ts_sec = _ts_to_seconds(ts_array[i])
            if t0 is None:
                t0 = ts_sec

            entry = {"_ts": ts_sec, "t": round(ts_sec - t0, 4)}

            # Translation
            trans = _pyarrow_to_py(batch.column(ELLIPSOID_COLS["translation"])[i])
            if trans is not None and isinstance(trans, list) and len(trans) > 0:
                t_vec = trans[0]
                if isinstance(t_vec, (list, tuple)) and len(t_vec) >= 3:
                    entry["tx"] = float(t_vec[0])
                    entry["ty"] = float(t_vec[1])
                    entry["tz"] = float(t_vec[2])

            # Quaternion
            quat = _pyarrow_to_py(batch.column(ELLIPSOID_COLS["quaternion"])[i])
            if quat is not None and isinstance(quat, list) and len(quat) > 0:
                q_vec = quat[0]
                if isinstance(q_vec, (list, tuple)) and len(q_vec) >= 4:
                    entry["qx"] = float(q_vec[0])
                    entry["qy"] = float(q_vec[1])
                    entry["qz"] = float(q_vec[2])
                    entry["qw"] = float(q_vec[3])

            # Half sizes
            hs = _pyarrow_to_py(batch.column(ELLIPSOID_COLS["half_sizes"])[i])
            if hs is not None and isinstance(hs, list) and len(hs) > 0:
                hs_vec = hs[0]
                if isinstance(hs_vec, (list, tuple)) and len(hs_vec) >= 3:
                    entry["sx"] = float(hs_vec[0])
                    entry["sy"] = float(hs_vec[1])
                    entry["sz"] = float(hs_vec[2])

            frames.append(entry)

    print(f"  Extracted {len(frames)} ellipsoid samples", flush=True)

    # --- 2) Query image plane data separately ---
    ip_data = _extract_image_plane_data(ds)

    # --- 3) Merge: for each ellipsoid frame, find nearest image plane data ---
    if ip_data:
        import bisect
        ip_times = [t for t, _ in ip_data]

        for entry in frames:
            ts = entry["_ts"]
            idx = bisect.bisect_left(ip_times, ts)

            # Find nearest neighbor
            best_idx = None
            if idx == 0:
                best_idx = 0
            elif idx >= len(ip_times):
                best_idx = len(ip_times) - 1
            else:
                if abs(ip_times[idx - 1] - ts) <= abs(ip_times[idx] - ts):
                    best_idx = idx - 1
                else:
                    best_idx = idx

            # Only attach if within 0.1s
            if best_idx is not None and abs(ip_times[best_idx] - ts) < 0.1:
                entry["verts"] = ip_data[best_idx][1]

    # Remove internal _ts key
    for entry in frames:
        entry.pop("_ts", None)

    print(f"  Final: {len(frames)} samples, "
          f"{sum(1 for e in frames if 'verts' in e)} with image plane verts",
          flush=True)
    return frames


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    print(f"Connecting to Rerun server at {SERVER_URL} ...", flush=True)
    client = rr.catalog.CatalogClient(SERVER_URL)
    ds = client.get_dataset(DATASET_NAME)
    print(f"Dataset: {ds.name}", flush=True)

    # --- Force data ---
    print("\nExporting force data ...", flush=True)
    force_data = _extract_scalar_series(ds, FORCE_ENTITIES)
    force_path = os.path.join(OUTPUT_DIR, f"{DATASET_NAME}_force.json")
    with open(force_path, "w") as f:
        json.dump(force_data, f)
    print(f"  Wrote {len(force_data)} samples -> {force_path}", flush=True)

    # --- World data (stiffness ellipsoid + wrist image plane) ---
    print("\nExporting world data ...", flush=True)
    world_data = _extract_world_data(ds)
    world_path = os.path.join(OUTPUT_DIR, f"{DATASET_NAME}_world.json")
    with open(world_path, "w") as f:
        json.dump(world_data, f)
    print(f"  Wrote {len(world_data)} samples -> {world_path}", flush=True)

    # Preview first entry
    if world_data:
        print(f"\n  First world entry: {json.dumps(world_data[0], indent=2)}", flush=True)

    print("\nDone!", flush=True)


if __name__ == "__main__":
    main()
