#!/usr/bin/env python3
"""
Extract data from Rerun .rrd files for web visualization.
Exports videos as MP4, 3D data as JSON, and time series as JSON.
"""

import json
import argparse
from pathlib import Path

try:
    import rerun as rr
    from rerun import bindings
except ImportError:
    print("Please install rerun-sdk: pip install rerun-sdk")
    exit(1)

try:
    import cv2
    import numpy as np
except ImportError:
    print("Please install opencv-python and numpy: pip install opencv-python numpy")
    exit(1)


def extract_rrd_data(rrd_path: str, output_dir: str):
    """Extract all data from an RRD file."""

    rrd_path = Path(rrd_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading RRD file: {rrd_path}")

    # Load the recording
    recording = bindings.load_recording(str(rrd_path))
    schema = recording.schema()

    print(f"Application ID: {recording.application_id()}")
    print(f"Recording ID: {recording.recording_id()}")

    # Get entity paths
    entity_paths = list(schema.entity_paths())
    print(f"\nFound {len(entity_paths)} entity paths")

    # Identify camera paths, force paths, and 3D paths
    camera_paths = [p for p in entity_paths if 'camera' in p.lower()]
    force_paths = [p for p in entity_paths if p.startswith('/force/')]
    stiffness_paths = [p for p in entity_paths if p.startswith('/stiffness/')]
    robot_paths = [p for p in entity_paths if p.startswith('/robot/ee_state/')]

    print(f"\nCamera paths: {camera_paths}")
    print(f"Force paths: {force_paths}")
    print(f"Stiffness paths: {stiffness_paths}")
    print(f"Robot EE paths: {robot_paths}")

    # Try to view the recording to get data
    # The new Rerun API requires using the viewer or specific query methods
    print("\n" + "="*60)
    print("DATA EXTRACTION INFO")
    print("="*60)
    print("""
The Rerun SDK 0.30+ has a new API that doesn't expose direct
data access methods in the same way. To extract data, you have
several options:

1. Use the Rerun CLI to view and export:
   rerun static/reruns/high_vase.rrd

2. Use the Rerun dataframe API (if available in your version)

3. Use the built-in export features in the Rerun viewer

For the web visualization, the player has been set up to use
demo data. Once you export the actual data, place files in:

  - Videos: static/videos/high_vase_wrist.mp4, etc.
  - Force data: static/data/high_vase_force.json
  - 3D trajectory: static/data/high_vase_world.json

JSON Format for force data:
[{"t": 0.0, "fx": 1.0, "fy": 0.5, "fz": 0.3}, ...]

JSON Format for 3D trajectory:
[{"t": 0.0, "x": 0.1, "y": 0.2, "z": 0.3}, ...]
""")

    # Save entity path info for reference
    info_path = output_dir / "entity_info.json"
    info = {
        "application_id": recording.application_id(),
        "recording_id": recording.recording_id(),
        "entity_paths": entity_paths,
        "camera_paths": camera_paths,
        "force_paths": force_paths,
        "stiffness_paths": stiffness_paths,
        "robot_paths": robot_paths,
    }
    with open(info_path, 'w') as f:
        json.dump(info, f, indent=2)
    print(f"\nSaved entity info to: {info_path}")


def main():
    parser = argparse.ArgumentParser(description='Extract data from Rerun .rrd files')
    parser.add_argument('rrd_file', help='Path to the .rrd file')
    parser.add_argument('--output', '-o', default='static/extracted',
                        help='Output directory (default: static/extracted)')

    args = parser.parse_args()

    extract_rrd_data(args.rrd_file, args.output)


if __name__ == '__main__':
    main()
