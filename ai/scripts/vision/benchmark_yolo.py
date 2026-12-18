"""Benchmark checkpoints against one explicitly selected and verified dataset."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import yaml

from ai.src.config import VISION, load_config, resolve
from ai.src.vision.benchmarks import SPECS
from ai.src.vision.runner import device, write_json
from ai.src.vision.validation import dataset


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=VISION / "benchmark.yaml")
    parser.add_argument("--dataset", choices=[*SPECS, "custom"])
    parser.add_argument("--split", choices=["val", "test"])
    parser.add_argument("--open-class", default="chair")
    parser.add_argument("--model", action="append", help="Override model list; repeat to compare")
    parser.add_argument("--device")
    parser.add_argument("--check", action="store_true", help="Check data and weights without inference")
    args = parser.parse_args()

    config = load_config(args.config)
    models = [resolve(p) for p in (args.model or [m["weights"] for m in config["models"]])]
    if not models or len(set(models)) != len(models):
        raise ValueError("Specify one or more distinct weights")
    eval_config = {k: v for k, v in config.items() if k not in ("models", "project", "name")}
    eval_config["split"] = args.split or eval_config.get("split", "val")
    if eval_config["split"] not in ("val", "test"):
        raise ValueError("Only val and test are supported")
    if any(k in eval_config for k in ("save_dir", "exist_ok", "stream", "fraction", "single_cls")):
        raise ValueError("Reserved run option")
    kind, spec, report = dataset(eval_config, args)
    for model in models:
        if not model.is_file() or model.suffix != ".pt" or not model.stat().st_size:
            raise FileNotFoundError(f"Missing or empty .pt file: {model}")
    print(json.dumps({"dataset": kind, "split": eval_config["split"],
                      "models": list(map(str, models)), "data": report}, indent=2))
    if args.check:
        print("Input checks passed. Model loading and inference were skipped.")
        return

    import torch
    from ai.src.vision.model_benchmark import benchmark_models, save_benchmark

    eval_config["device"] = device(args.device or eval_config["device"], torch)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    name = config["name"]
    if not name or Path(name).name != name or name in (".", ".."):
        raise ValueError("Invalid benchmark name")
    output_dir = resolve(config["project"]) / f"{name}_{kind}_{eval_config['split']}_{stamp}"
    output_dir.mkdir(parents=True, exist_ok=False)
    data_yaml = output_dir / "dataset.yaml"
    data_yaml.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    eval_config.update(data=str(data_yaml), project=str(output_dir))
    write_json(output_dir / "run.json", {"dataset": kind, "settings": eval_config,
                                         "models": list(map(str, models)), "data": report})
    try:
        df = benchmark_models(models, eval_config, names=spec["names"],
                              expected=report[eval_config["split"]]["per_class"])
        df.insert(0, "scope", report.get("benchmark", {}).get("scope", "YOLO detection validation"))
        df.insert(0, "split", eval_config["split"])
        df.insert(0, "dataset", kind)
        print(f"Saved: {save_benchmark(df, output_dir / 'benchmark.csv')}")
    except Exception as error:
        write_json(output_dir / "error.json", {"type": type(error).__name__, "message": str(error)})
        raise


if __name__ == "__main__":
    main()
