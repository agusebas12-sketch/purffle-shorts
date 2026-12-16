#!/usr/bin/env python3
"""Render an episode using the measured scene and dialogue timing from Qwen3."""

from __future__ import annotations

import argparse

from purffle_shorts.motion import MotionRenderError, render_motion_manifest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render an MP4 aligned to a Qwen3 audio timing report."
    )
    parser.add_argument("motion_manifest", help="Path to motion-manifest.json")
    parser.add_argument("audio_timing", help="Path to the timing JSON emitted by audio production")
    parser.add_argument("output", help="New MP4 destination; existing files are never overwritten")
    args = parser.parse_args()
    try:
        result = render_motion_manifest(
            args.motion_manifest,
            args.output,
            audio_timing_path=args.audio_timing,
        )
    except MotionRenderError as exc:
        parser.exit(2, f"ERROR: {exc}\n")
    print(f"VIDEO RENDERED: {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
