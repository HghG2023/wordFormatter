from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageStat


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare two equal-length PNG page render sets.")
    parser.add_argument("--original", required=True)
    parser.add_argument("--rebuilt", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--threshold", type=int, default=12)
    args = parser.parse_args()
    original = sorted(Path(args.original).glob("page-*.png"))
    rebuilt = sorted(Path(args.rebuilt).glob("page-*.png"))
    if len(original) != len(rebuilt):
        raise ValueError(f"Page count differs: {len(original)} != {len(rebuilt)}")
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    pages = []
    changed = []
    for index, (before_path, after_path) in enumerate(zip(original, rebuilt), start=1):
        before = Image.open(before_path).convert("RGB")
        after = Image.open(after_path).convert("RGB")
        if before.size != after.size:
            raise ValueError(f"Page {index} size differs: {before.size} != {after.size}")
        diff = ImageChops.difference(before, after)
        stat = ImageStat.Stat(diff)
        rmse = math.sqrt(sum(value * value for value in stat.rms) / 3)
        gray = diff.convert("L")
        mask = gray.point(lambda value: 255 if value > args.threshold else 0)
        histogram = mask.histogram()
        changed_pixels = int(histogram[255])
        ratio = changed_pixels / (before.width * before.height)
        bbox = mask.getbbox()
        item = {
            "page": index,
            "rmse": round(rmse, 6),
            "changed_pixel_ratio": round(ratio, 8),
            "changed_pixels": changed_pixels,
            "difference_bbox": list(bbox) if bbox else None,
        }
        pages.append(item)
        if bbox:
            changed.append(item)
            _comparison(before, after, mask, index).save(output / f"page-{index:03d}-comparison.png")
    report = {
        "schema_version": "rendered-page-diff-v1",
        "status": "passed" if len(original) == len(rebuilt) else "failed",
        "page_count_original": len(original),
        "page_count_rebuilt": len(rebuilt),
        "changed_page_count": len(changed),
        "unchanged_page_count": len(pages) - len(changed),
        "maximum_changed_pixel_ratio": max((item["changed_pixel_ratio"] for item in changed), default=0.0),
        "maximum_rmse": max((item["rmse"] for item in changed), default=0.0),
        "changed_pages": changed,
        "pages": pages,
    }
    (output / "rendered_page_diff.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: report[key] for key in report if key != "pages" and key != "changed_pages"}, ensure_ascii=False))
    print("changed_pages", [item["page"] for item in changed])
    return 0


def _comparison(before: Image.Image, after: Image.Image, mask: Image.Image, page: int) -> Image.Image:
    scale = min(1.0, 720 / before.width)
    size = (round(before.width * scale), round(before.height * scale))
    left = before.resize(size)
    middle = after.resize(size)
    heat = Image.new("RGB", before.size, "white")
    heat.paste((255, 0, 0), mask=mask)
    right = heat.resize(size)
    header = 38
    canvas = Image.new("RGB", (size[0] * 3, size[1] + header), "white")
    canvas.paste(left, (0, header))
    canvas.paste(middle, (size[0], header))
    canvas.paste(right, (size[0] * 2, header))
    draw = ImageDraw.Draw(canvas)
    draw.text((8, 10), f"Page {page} — original", fill="black")
    draw.text((size[0] + 8, 10), "rebuilt", fill="black")
    draw.text((size[0] * 2 + 8, 10), "pixel difference", fill="black")
    return canvas


if __name__ == "__main__":
    raise SystemExit(main())
