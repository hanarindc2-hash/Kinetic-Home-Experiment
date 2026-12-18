from pathlib import Path

from ai.src.vision.validation import check_model


def get_model_size(weights: str | Path) -> float:
    """Model weights size in MiB."""
    path = Path(weights)
    if not path.is_file():
        raise FileNotFoundError(path)
    return round(path.stat().st_size / (1024 ** 2), 2)


def benchmark_model(weights: str | Path, eval_config: dict, *, names=None,
                    expected=None) -> dict:
    """Evaluate a checkpoint using the same class space and split."""
    from ultralytics import YOLO

    path = Path(weights)
    if not path.is_file():
        raise FileNotFoundError(path)
    model = YOLO(str(path))
    if model.task != "detect":
        raise ValueError(f"Expected detection model: {path}")
    if names is not None:
        check_model(model, names)

    metrics = model.val(**eval_config)
    if expected is not None:
        actual = {names[i]: int(n) for i, n in enumerate(metrics.nt_per_class) if n}
        if actual != expected:
            raise ValueError(f"Loaded annotation counts differ from preflight: {actual}")
    latency = float(metrics.speed["inference"])
    total = sum(float(metrics.speed[k]) for k in ("preprocess", "inference", "postprocess"))
    return {
        "model": str(path),
        "Precision": float(metrics.box.mp),
        "Recall": float(metrics.box.mr),
        "mAP50": float(metrics.box.map50),
        "mAP50-95": float(metrics.box.map),
        "latency_ms": latency,
        "size_mib": get_model_size(path),
        "FPS": 1000 / latency if latency > 0 else None,
        "total_latency_ms": total,
        "estimated_pipeline_fps": 1000 / total if total > 0 else None,
    }


def benchmark_models(models: list[str | Path], eval_config: dict, *,
                     names=None, expected=None):
    """Evaluate each checkpoint with identical settings; return a DataFrame."""
    import pandas as pd

    rows = [benchmark_model(w, eval_config, names=names, expected=expected) for w in models]
    return pd.DataFrame(rows)


def save_benchmark(df, output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    return path
