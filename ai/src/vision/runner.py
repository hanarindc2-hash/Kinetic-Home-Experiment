"""Shared Vision CLI. Keep dataset selection and file paths explicit."""
import argparse
import hashlib
import json
import platform
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import yaml

from ai.src.config import ROOT, VISION, load_config, resolve
from ai.src.vision.validation import check_model, dataset


def arguments(mode):
    p = argparse.ArgumentParser()
    p.add_argument("--config", default=VISION / (mode + ".yaml"))
    p.add_argument("--model", help="Local .pt file, relative to repo or absolute")
    p.add_argument("--device", help="auto, cpu, or CUDA index")
    p.add_argument("--check", action="store_true", help="Validate inputs without loading a model or starting a run")
    p.add_argument("--download-weights", action="store_true", help="Allow download of the default yolo26n.pt")
    if mode == "predict":
        p.add_argument("--source")
    if mode == "evaluate":
        p.add_argument("--dataset", choices=["coco", "coco_holdout", "homeobjects", "openimages", "custom"])
        p.add_argument("--open-class", default="chair")
        p.add_argument("--split", choices=["val", "test"])
    if mode == "train":
        p.set_defaults(dataset=None, open_class=None)
    return p.parse_args()


def device(value, torch):
    value = str(value)
    if value == "auto":
        return 0 if torch.cuda.is_available() else "cpu"
    if value == "cpu":
        return value
    if not value.isdigit() or int(value) >= torch.cuda.device_count():
        raise ValueError(f"Unavailable device {value}, try --device cpu")
    return int(value)


def revision():
    if not (ROOT / ".git").exists() or not shutil.which("git"):
        return None
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip() or None


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def run(mode):
    args = arguments(mode)
    cfg = load_config(args.config)
    required = {"predict": ("source",), "evaluate": ("data",), "train": ("data",), "export": ("format",)}
    for field in ("model", "project", "name", "device", "imgsz", "batch", *required[mode]):
        if field not in cfg or cfg[field] is None:
            raise ValueError(f"Missing configuration key: {field}")
    for field in ("imgsz", "batch"):
        if type(cfg[field]) is not int or cfg[field] <= 0:
            raise ValueError(f"Expected a positive integer: {field}")
    weights = resolve(args.model or cfg["model"])
    cfg.pop("model")
    project = resolve(cfg.pop("project"))
    name = cfg.pop("name")
    if not name or Path(name).name != name or name in (".", ".."):
        raise ValueError("Invalid run name")
    if any(k in cfg for k in ("save_dir", "exist_ok", "stream", "fraction", "single_cls")):
        raise ValueError("Reserved run option")
    report = {}
    spec = None
    if mode in ("train", "evaluate"):
        if mode == "evaluate":
            cfg["split"] = args.split or cfg.get("split", "val")
            if cfg["split"] not in ("val", "test"):
                raise ValueError("Only val and test are evaluation splits")
        kind, spec, report = dataset(cfg, args, training=mode == "train")
        if mode == "evaluate":
            name = f"{name}_{kind}_{cfg['split']}"
            if kind == "openimages":
                name += "_" + args.open_class
    elif mode == "predict":
        source = resolve(args.source or cfg["source"])
        files = list(source.iterdir()) if source.is_dir() else [source]
        found = [p for p in files if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".bmp")]
        if not found or any(p.stat().st_size == 0 for p in found):
            raise ValueError(f"No usable images or an empty image in {source}")
        cfg["source"] = str(source)
        report = {"input_images": len(found)}
    elif cfg.get("format") != "onnx":
        raise ValueError("Only ONNX export is supported")

    import torch
    import ultralytics
    from ultralytics.cfg import get_cfg
    cfg["device"] = device(args.device or cfg["device"], torch)
    get_cfg(overrides=cfg)
    print(json.dumps({"mode": mode, "device": cfg["device"], "weights": str(weights),
                      "output_parent": str(project), "data": report}, indent=2))
    if not weights.is_file():
        if (not args.download_weights or args.check or weights != resolve("ai/models/yolo26n.pt")):
            raise FileNotFoundError(f"{weights}. Supply --model, or use --download-weights without --check for the default model.")
        from ultralytics.utils.downloads import attempt_download_asset
        weights.parent.mkdir(parents=True, exist_ok=True)
        attempt_download_asset(str(weights))
    if weights.suffix != ".pt" or not weights.is_file() or not weights.stat().st_size:
        raise ValueError(f"Missing or empty .pt file: {weights}")
    if args.check:
        print("Input checks passed. Model loading and inference were skipped.")
        return

    from ai.src.vision.trainer import load_model, train_model
    from ai.src.vision.predictor import predict_model
    from ai.src.vision.evaluator import evaluate_model, extract_metrics
    from ai.src.vision.exporter import export_model
    model = None if mode == "export" else load_model(weights)
    if model is not None and model.task != "detect":
        raise ValueError("Expected an object detection model")
    if mode == "evaluate":
        check_model(model, spec["names"])
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    out = project / f"{name}_{stamp}"
    out.mkdir(parents=True, exist_ok=False)
    if spec:
        path = out / "dataset.yaml"
        path.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
        cfg["data"] = str(path)
    if mode != "export":
        cfg.update(project=str(project), name=out.name, exist_ok=True)
    with weights.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    info = {"mode": mode, "utc": stamp, "commit": revision(), "weights": str(weights),
            "sha256": digest, "python": platform.python_version(), "ultralytics": ultralytics.__version__,
            "torch": torch.__version__, "device": "cpu" if cfg["device"] == "cpu" else torch.cuda.get_device_name(cfg["device"]),
            "settings": cfg, "data": report}
    write_json(out / "run.json", info)
    print(f"Run: {out}")
    try:
        if mode == "evaluate":
            evaluation = evaluate_model(model, cfg)
            expected = report[cfg["split"]]
            actual = {spec["names"][i]: int(n) for i, n in enumerate(evaluation.nt_per_class) if n}
            if actual != expected["per_class"]:
                raise ValueError(f"Loaded annotation counts differ from preflight: {actual}")
            result = extract_metrics(evaluation)
            result.update(dataset=kind, split=cfg["split"], images=expected["images"],
                          objects=actual, scope=report.get("benchmark", {}).get("scope", "YOLO detection validation"))
        elif mode == "predict":
            result = predict_model(model, cfg)
            if result["images"] != report["input_images"]:
                raise ValueError(f"Expected {report['input_images']} images, processed {result['images']}")
        elif mode == "train":
            train_model(model, cfg)
            best = Path(model.trainer.best)
            if not best.is_file():
                raise FileNotFoundError(best)
            result = {"best": str(best.resolve())}
        else:
            result = {"onnx": str(export_model(weights, cfg, out))}
        write_json(out / "metrics.json" if mode == "evaluate" else out / "result.json", result)
        print(json.dumps(result, indent=2))
        return result
    except Exception as exc:
        write_json(out / "error.json", {"type": type(exc).__name__, "message": str(exc)})
        raise
