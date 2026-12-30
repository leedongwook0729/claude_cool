#!/usr/bin/env python3
"""Offline HWP 5.0 -> HWPX converter powered by bundled python-hwpx."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from asset_loader import ensure_python_hwpx
ensure_python_hwpx()

from hwpx import HwpxDocument


def convert_hwp(input_path: Path, output_path: Path) -> None:
    doc = HwpxDocument.open(str(input_path))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert .hwp (5.0) to .hwpx")
    parser.add_argument("input", type=Path, help="Input .hwp file")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Output .hwpx file")
    args = parser.parse_args()

    out = args.output or args.input.with_suffix(".hwpx")
    convert_hwp(args.input, out)
    print(f"변환 완료: {args.input} -> {out} ({out.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
