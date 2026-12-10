"""Reproduce fixture-only signal/pixel checks; these are not quality/identity metrics."""

import json
import os
import runpy
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[3]
directory = Path(__file__).resolve().parent
helpers = runpy.run_path(str(ROOT / "media_core/tests/test_pipeline.py"))
binary = os.environ.get("RW_FFMPEG", "ffmpeg")
result = json.loads((directory / "offline-result.json").read_text(encoding="utf-8"))
output = Path(result["output_path"])
source = ROOT / "demo_data/offline-demo.mp4"
before = helpers["image"](binary, source)
after = helpers["image"](binary, output)
cv2.imwrite(str(directory / "offline-input-frame.png"), before)
cv2.imwrite(str(directory / "offline-draft-frame.png"), after)
original = helpers["audio"](binary, source)
processed = helpers["audio"](binary, output)
metrics = {
    "scope": "Synthetic tones/pixels only; no recall/WER/re-identification/4K/live claims",
    "source_samples": len(original),
    "draft_samples": len(processed),
    "sample_rate": 16000,
    "source_face_region_mean_bgr": float(before[200:380, 160:300].mean()),
    "draft_face_region_mean_bgr": float(after[200:380, 160:300].mean()),
    "draft_text_region_mean_bgr": float(after[435:475, 650:1100].mean()),
    "source_pii_interval_rms_s16": helpers["rms"](original[18000:25000]),
    "draft_pii_interval_rms_s16": helpers["rms"](processed[18000:25000]),
    "source_tone_peak_hz": helpers["peak"](original[4000:12000]),
    "draft_tone_peak_hz": helpers["peak"](processed[4000:12000]),
}
(directory / "synthetic-transform-checks.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
print(json.dumps(metrics, indent=2))
