"""Prepare disjoint, labeled local val/test splits from COCO val2017.

The result is a local YOLO detection benchmark, not official COCO test-dev.
Only validation images and instance metadata are needed; training is untouched.
"""
import json
import math
import random
import shutil
import tempfile
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from urllib.request import urlopen

from ai.src.vision.benchmarks import EXTERNAL, NAMES, dataset_file
from ai.src.config import load_config, resolve

URL_ROOT = "https://images.cocodataset.org"
VAL_URL = URL_ROOT + "/zips/val2017.zip"
ANN_URL = URL_ROOT + "/annotations/annotations_trainval2017.zip"
ANN_MEMBER = "annotations/instances_val2017.json"


def archive_download(url, path):
    """Do not leave a partially downloaded file under the final ZIP name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        return path
    partial = path.with_suffix(path.suffix + ".part")
    if partial.exists():
        raise FileExistsError(f"Remove or rename unfinished download: {partial}")
    print(f"Downloading {url} -> {path}", flush=True)
    try:
        with urlopen(url, timeout=120) as response, partial.open("xb") as output:
            shutil.copyfileobj(response, output, length=1024 * 1024)
        with zipfile.ZipFile(partial):
            pass
        partial.rename(path)
    except Exception:
        partial.unlink(missing_ok=True)
        raise
    return path


def first_file(paths):
    return next((p for p in paths if p.is_file()), None)


def annotations(root, download=False):
    json_path = root / ANN_MEMBER
    if json_path.is_file():
        return json.loads(json_path.read_bytes())
    # Reuse a previously downloaded Ultralytics labels ZIP if it contains JSON.
    candidates = [root / "annotations_trainval2017.zip",
                  root.parent / "annotations_trainval2017.zip",
                  root / "coco2017labels.zip", root.parent / "coco2017labels.zip"]
    for archive in candidates:
        if not archive.is_file():
            continue
        try:
            with zipfile.ZipFile(archive) as z:
                for member in (ANN_MEMBER, "coco/" + ANN_MEMBER):
                    if member in z.namelist():
                        return json.loads(z.read(member))
        except (zipfile.BadZipFile, KeyError):
            print(f"Cannot read annotations from {archive}; trying other sources")
    if not download:
        raise FileNotFoundError(f"Provide {json_path} or run with --download")
    archive = root / "annotations_trainval2017.zip"
    archive_download(ANN_URL, archive)
    try:
        with zipfile.ZipFile(archive) as z:
            return json.loads(z.read(ANN_MEMBER))
    except (zipfile.BadZipFile, KeyError) as error:
        raise ValueError(f"Invalid annotation ZIP: {archive}. Rename it and retry.") from error


def select_splits(records, seed, test_fraction, max_images=None):
    if not 0 < test_fraction < 1:
        raise ValueError("--test-fraction must be between 0 and 1")
    ids = sorted(records)
    if max_images is not None and max_images < 2:
        raise ValueError("--max-images must be at least 2")
    random.Random(seed).shuffle(ids)
    ids = ids[:max_images]
    if len(ids) < 2:
        raise ValueError("Need at least two images")
    n_test = max(1, min(len(ids) - 1, round(len(ids) * test_fraction)))
    return {"val": ids[n_test:], "test": ids[:n_test]}


def convert_rows(data, records):
    # COCO category IDs have gaps: map by canonical names, not category_id - 1.
    ids = {name: i for i, name in NAMES.items()}
    mapping = {c["id"]: ids[c["name"]] for c in data["categories"]}
    if set(mapping.values()) != set(NAMES) or len(mapping) != len(NAMES):
        raise ValueError("Unexpected COCO 80-class annotation dictionary")
    rows = defaultdict(list)
    ignored_crowd = 0
    invalid_boxes = 0
    seen = set()
    for a in data["annotations"]:
        image_id = a["image_id"]
        if image_id not in records:
            continue
        if a.get("iscrowd"):
            ignored_crowd += 1
            continue
        im = records[image_id]
        w, h = im["width"], im["height"]
        x, y, bw, bh = map(float, a["bbox"])
        if not all(math.isfinite(v) for v in (x, y, bw, bh, w, h)) or w <= 0 or h <= 0:
            invalid_boxes += 1
            continue
        # Clip to the image boundary for normalized YOLO coordinates.
        x0, y0 = max(0.0, x), max(0.0, y)
        x1, y1 = min(w, x + bw), min(h, y + bh)
        if not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
            invalid_boxes += 1
            continue
        row = (mapping[a["category_id"]], (x0+x1)/(2*w), (y0+y1)/(2*h),
               (x1-x0)/w, (y1-y0)/h)
        # Avoid duplicate rows that Ultralytics would silently remove.
        line = f"{row[0]} " + " ".join(f"{v:.10g}" for v in row[1:])
        if (image_id, line) not in seen:
            rows[image_id].append((row[0], line))
            seen.add((image_id, line))
    return rows, ignored_crowd, invalid_boxes


def prepare(root=None, dest=None, *, download=False, seed=42, test_fraction=.2,
            max_images=None):
    root = Path(root or EXTERNAL / "coco")
    spec = load_config(dataset_file("coco_holdout"))
    dest = Path(dest or resolve(spec["path"]))
    if dest.exists():
        raise FileExistsError(f"Refusing to overwrite {dest}; preserve or rename it first.")
    data = annotations(root, download)
    records = {r["id"]: r for r in data["images"]}
    if len(records) != len(data["images"]):
        raise ValueError("Duplicate COCO image ID")
    filenames = [r["file_name"] for r in records.values()]
    if len(set(filenames)) != len(filenames) or any(
        Path(n).name != n or Path(n).suffix.lower() != ".jpg" for n in filenames
    ):
        raise ValueError("Invalid or duplicate COCO image filename")
    splits = select_splits(records, seed, test_fraction, max_images)
    selected = {i: records[i] for ids in splits.values() for i in ids}
    rows, ignored_crowd, invalid_boxes = convert_rows(data, selected)
    summaries = {}
    wanted = {}
    for split, ids in splits.items():
        counts = Counter(cid for i in ids for cid, _ in rows[i])
        if not counts:
            raise ValueError(f"No usable boxes in {split}; increase the sample size.")
        summaries[split] = {"images": len(ids), "boxes": sum(counts.values()),
                            "per_class": {NAMES[cid]: n for cid, n in counts.items()}}
        for i in ids:
            name = records[i]["file_name"]
            wanted[name] = first_file([root / "images/val2017" / name,
                                      root / "val2017" / name])
    zpath = None
    if any(p is None for p in wanted.values()):
        zpath = first_file([root / "val2017.zip", root / "images/val2017.zip",
                            root.parent / "val2017.zip"])
        if zpath is None:
            if not download:
                raise FileNotFoundError(f"Provide COCO val2017 images or run with --download: {root}")
            zpath = archive_download(VAL_URL, root / "val2017.zip")
        if not zipfile.is_zipfile(zpath):
            raise ValueError(f"Invalid ZIP: {zpath}. Rename it and retry with --download.")
    manifest = {"kind": "coco_holdout", "source": "COCO val2017", "seed": seed,
                "test_fraction": test_fraction, "max_images": max_images,
                "scope": "local disjoint subsets of COCO val2017; non-crowd YOLO boxes",
                "ignored_crowd": ignored_crowd, "invalid_boxes": invalid_boxes, "splits": summaries}
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        stage = Path(temp) / "data"
        z = zipfile.ZipFile(zpath) if zpath else None
        try:
            for split, ids in splits.items():
                image_dir = stage / "images" / split
                label_dir = stage / "labels" / split
                image_dir.mkdir(parents=True)
                label_dir.mkdir(parents=True)
                for i in ids:
                    name = records[i]["file_name"]
                    output = image_dir / name
                    if wanted[name] is not None:
                        shutil.copyfile(wanted[name], output)
                    else:
                        # Read only known image members; never extract arbitrary paths.
                        with z.open("val2017/" + name) as src, output.open("wb") as dst:
                            shutil.copyfileobj(src, dst)
                    if output.stat().st_size == 0:
                        raise ValueError(f"Empty COCO image: {name}")
                    (label_dir / (Path(name).stem + ".txt")).write_text(
                        "".join(line + "\n" for _, line in rows[i]), encoding="utf-8")
        finally:
            if z is not None:
                z.close()
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        stage.rename(dest)
    print(json.dumps(manifest, indent=2))
    return manifest
