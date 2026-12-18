"""Check the selected split and class space before creating any experiment."""
import json
import zipfile
from collections import Counter
from pathlib import Path

from ai.src.config import load_config, resolve
from ai.src.vision.benchmarks import (
    NAMES, SPECS, box, dataset_file, images, signature, target,
)

CUSTOM = resolve("ai/datasets/vision/datasets.yaml")


def confirm_backgrounds(root, missing):
    if not missing:
        return
    file = root / "annotations/instances_val2017.json"
    if file.exists():
        data = json.loads(file.read_bytes())
    else:
        archive = root.parent / "coco2017labels.zip"
        if not archive.exists():
            raise FileNotFoundError(f"Cannot verify {len(missing)} missing labels. Provide {file} or {archive}")
        with zipfile.ZipFile(archive) as z:
            data = json.loads(z.read("coco/annotations/instances_val2017.json"))
    annotated = {x["image_id"] for x in data["annotations"]}
    backgrounds = {Path(x["file_name"]).stem for x in data["images"] if x["id"] not in annotated}
    if missing - backgrounds:
        raise ValueError(f"Unverified missing labels: {sorted(missing - backgrounds)[:5]}")


def inspect_split(spec, split, allowed, kind):
    if not spec.get(split):
        raise ValueError(f"Undefined {split} split for {kind}")
    root = Path(spec["path"])
    relative = Path(spec[split])
    if relative.parts[0] != "images" or ".." in relative.parts:
        raise ValueError(f"Expected images/<split>, got {relative}")
    files = images(root / relative)
    labels = root / "labels" / Path(*relative.parts[1:])
    by_id = {p.stem: p for p in labels.glob("*.txt")}
    missing = files.keys() - by_id.keys()
    if kind == "coco" and split == "val":
        confirm_backgrounds(root, missing)
    elif missing:
        raise ValueError(f"Missing {len(missing)} label files in {labels}. Use empty TXT for confirmed backgrounds.")
    if by_id.keys() - files.keys():
        raise ValueError(f"Orphan labels in {labels}")
    counts = Counter()
    for p in by_id.values():
        for line in p.read_text().splitlines():
            if line.strip():
                try:
                    cid, _ = box(line, allowed)
                except ValueError as error:
                    raise ValueError(f"{p}: {error}") from error
                counts[cid] += 1
    if not counts:
        raise ValueError(f"No labeled objects in {labels}")
    return dict(images=len(files), boxes=sum(counts.values()), missing_verified=len(missing),
                per_class={spec["names"][k]: n for k, n in counts.items()})


def dataset(cfg, args, training=False):
    files = {k: dataset_file(k) for k in SPECS}
    files["custom"] = CUSTOM
    path = files[args.dataset] if args.dataset else resolve(cfg["data"])
    kind = next((k for k, p in files.items() if p == path), None)
    if kind is None:
        raise ValueError(f"Unknown dataset config: {path}. Use a registered config.")
    if training and kind != "custom":
        raise ValueError("Training requires the custom dataset.")
    spec = load_config(path)
    names = spec["names"]
    if not isinstance(names, dict) or set(names) != set(range(spec["nc"])) or len(set(names.values())) != len(names):
        raise ValueError("Expected unique, contiguous class IDs and names")
    if kind != "custom" and names != NAMES:
        raise ValueError("COCO class dictionary mismatch")
    allowed = list(names)
    root = resolve(spec["path"])
    manifest = None
    if kind in ("homeobjects", "openimages"):
        root, allowed = target(kind, args.open_class)
        manifest = json.loads((root / "manifest.json").read_text())
        if manifest.get("signature") != signature(kind, allowed):
            raise ValueError("Benchmark policy changed. Rebuild in a fresh directory.")
        cfg["classes"] = allowed
    elif kind == "coco_holdout":
        manifest = json.loads((root / "manifest.json").read_text())
        if manifest.get("kind") != kind or manifest.get("source") != "COCO val2017":
            raise ValueError("Unexpected COCO holdout manifest")
        val_ids = set(images(root / spec["val"]))
        test_ids = set(images(root / spec["test"]))
        if val_ids & test_ids:
            raise ValueError("COCO holdout val/test image IDs overlap")
    if kind not in ("homeobjects", "openimages") and "classes" in cfg:
        raise ValueError("Only mapped benchmarks support a class filter in this runner.")
    spec["path"] = str(root)
    splits = ("train", "val") if training else (cfg["split"],)
    report = {s: inspect_split(spec, s, allowed, kind) for s in splits}
    if kind == "coco_holdout":
        expected = manifest["splits"][cfg["split"]]
        if any(report[cfg["split"]][k] != expected[k] for k in ("images", "boxes", "per_class")):
            raise ValueError("COCO holdout differs from preparation manifest")
        report["benchmark"] = manifest
    elif manifest:
        if any(report["val"][k] != manifest[k] for k in ("images", "boxes", "per_class")):
            raise ValueError("Dataset differs from the conversion manifest")
        report["benchmark"] = manifest
    return kind, spec, report


def check_model(model, names):
    actual = model.names
    if isinstance(actual, list):
        actual = dict(enumerate(actual))
    if actual != names:
        raise ValueError("Checkpoint class IDs/names do not match the evaluation dataset")
