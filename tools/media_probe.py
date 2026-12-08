#!/usr/bin/env python3
"""Print ffprobe metadata for one local media file."""
import argparse
import json
import shutil
import subprocess
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Inspect local media streams and container metadata with ffprobe."
    )
    parser.add_argument("file", type=Path, help="path to a local media file")
    args = parser.parse_args(argv)

    if not args.file.is_file():
        parser.error(f"media file does not exist or is not a regular file: {args.file}")

    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        parser.error("ffprobe executable not found on PATH")

    try:
        result = subprocess.run(
            [
                ffprobe, "-v", "error", "-show_streams", "-show_format",
                "-of", "json", str(args.file),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "stderr", None) or str(exc)
        parser.exit(2, f"{parser.prog}: error: ffprobe failed: {detail.strip()}\n")

    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        parser.exit(2, f"{parser.prog}: error: ffprobe returned invalid JSON: {exc}\n")

    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
