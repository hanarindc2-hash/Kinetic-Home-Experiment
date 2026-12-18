"""Convert original annotations into separate, versioned COCO-ID subsets."""
import csv
import hashlib
import json
import math
import shutil
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from ai.src.config import VISION, load_config, resolve

SPECS = {"coco": "coco", "coco_holdout": "coco_holdout", "homeobjects": "homeobject_coco", "openimages": "openimages_coco"}
EXTERNAL = resolve("ai/datasets/vision/external")
MAPPING = load_config(VISION / "mapping.yaml")
NAMES = load_config(VISION / "datasets/coco.yaml")["names"]
IDS = {name: i for i, name in NAMES.items()}


def dataset_file(kind):
    return VISION / "datasets" / (SPECS[kind] + ".yaml")


def target(kind, category):
    spec = load_config(dataset_file(kind))
    if spec["names"] != NAMES or spec["nc"] != 80:
        raise ValueError("Expected the COCO 80-class dictionary")
    path = resolve(spec["path"])
    if kind == "openimages":
        if category not in MAPPING[kind].values():
            raise ValueError(f"Select --open-class from {list(MAPPING[kind].values())}")
        return path / str(IDS[category]), [IDS[category]]
    return path, sorted(IDS[n] for n in MAPPING[kind].values())


def images(folder):
    paths = sorted(p for p in folder.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    by_id = {p.stem: p for p in paths}
    if not paths or len(paths) != len(by_id) or any(not p.stat().st_size for p in paths):
        raise ValueError(f"Empty images or duplicate image IDs in {folder}")
    return by_id


def box(line, valid):
    fields = line.split()
    if len(fields) != 5:
        raise ValueError(f"Expected a detection label, got {line!r}")
    cid = int(fields[0])
    xywh = list(map(float, fields[1:]))
    if cid not in valid or not all(math.isfinite(x) and 0 <= x <= 1 for x in xywh) or min(xywh[2:]) <= 0:
        raise ValueError(f"Invalid class or bounding box: {line!r}")
    return cid, xywh


def home_data(base):
    names = load_config(base / "HomeObjects-3K.yaml")["names"]
    if isinstance(names, list):
        names = dict(enumerate(names))
    mapping = MAPPING["homeobjects"]
    if not set(mapping).issubset(names.values()):
        raise ValueError("Unexpected HomeObjects class dictionary")
    counts = Counter()
    samples = {}
    for key, image in images(base / "images/val").items():
        rows = []
        for line in (base / "labels/val" / (key + ".txt")).read_text().splitlines():
            if not line.strip():
                continue
            source, xywh = box(line, names)
            name = names[source]
            if name in mapping:
                rows.append((IDS[mapping[name]], xywh))
            else:
                counts[name] += 1
        samples[key] = image, rows  # Preserve backgrounds for the selected classes.
    return samples, {"excluded_objects": dict(counts)}


def open_data(base, category):
    files = images(base / "data")
    with (base / "metadata/classes.csv").open(encoding="utf-8-sig", newline="") as f:
        classes = dict(csv.reader(f))
    matching = {k for k, name in classes.items() if MAPPING["openimages"].get(name) == category}
    if not matching:
        raise ValueError(f"Class metadata missing for {category}")
    grouped = defaultdict(list)
    excluded = set()
    with (base / "labels/detections.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = row["ImageID"]
            if key not in files or row["LabelName"] not in matching:
                continue
            if float(row["Confidence"]) != 1 or any(row[k] != "0" for k in ("IsGroupOf", "IsDepiction", "IsInside")):
                excluded.add(key)
                continue
            x1, y1, x2, y2 = (float(row[k]) for k in ("XMin", "YMin", "XMax", "YMax"))
            if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
                raise ValueError(f"Invalid Open Images coordinates for {key}")
            grouped[key].append((IDS[category], [(x1+x2)/2, (y1+y2)/2, x2-x1, y2-y1]))
    # Absence of a row does not prove that the class is absent.
    selected = {k: (files[k], v) for k, v in grouped.items() if k not in excluded}
    return selected, {"source_images": len(files), "ambiguous_images": len(excluded)}


def signature(kind, classes):
    policy = {"version": 1, "kind": kind, "classes": classes, "names": NAMES, "mapping": MAPPING[kind]}
    return hashlib.sha256(json.dumps(policy, sort_keys=True).encode()).hexdigest()


def prepare(kind, category=None, dry_run=False, source=None, destination=None):
    dest, allowed = target(kind, category)
    dest = Path(destination or dest)
    if kind == "homeobjects":
        samples, details = home_data(source or EXTERNAL / "homeobject-3k")
    else:
        samples, details = open_data(source or EXTERNAL / "open-images/open-images-v7/validation", category)
    counts = Counter(cid for _, rows in samples.values() for cid, _ in rows)
    if not counts or set(counts) - set(allowed):
        raise ValueError("No usable boxes or unexpected class IDs")
    report = dict(kind=kind, classes=allowed, images=len(samples), boxes=sum(counts.values()),
                  per_class={NAMES[k]: v for k, v in counts.items()}, signature=signature(kind, allowed),
                  scope="positive-only, single class" if kind == "openimages" else "mapped subset, all validation images",
                  **details)
    print(dest, json.dumps(report, ensure_ascii=False, indent=2))
    if dry_run:
        return report
    if dest.exists():
        raise FileExistsError(f"Refusing to replace {dest}. Preserve the old benchmark before rebuilding.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "data"
        for sub in ("images/val", "labels/val"):
            (stage / sub).mkdir(parents=True)
        for key, (image, rows) in samples.items():
            shutil.copyfile(image, stage / "images/val" / image.name)
            text = "".join(f"{i} " + " ".join(f"{x:.10g}" for x in coords) + "\n" for i, coords in rows)
            (stage / "labels/val" / (key + ".txt")).write_text(text)
        (stage / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
        stage.rename(dest)
    return report
