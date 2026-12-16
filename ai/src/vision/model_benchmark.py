from pathlib import Path
from ultralytics import YOLO

import pandas as pd


def get_model_size(weights: str | Path) -> float:
    """모델 가중치 파일의 크기를 MiB 단위로 반환한다."""

    path = Path(weights)
    
    if not path.is_file():
        raise FileNotFoundError(path)

    size_bytes = path.stat().st_size
    size_mib = size_bytes / (1024 ** 2)

    return round(size_mib, 2)

def benchmark_model(weights: str | Path, eval_config: dict) -> dict:
    """개별 모델을 평가하고 결과를 딕셔너리로 반환한다."""
    path = Path(weights)
    
    if not path.is_file():
        raise FileNotFoundError(path)
        
    model = YOLO(str(path))
    metrics = model.val(**eval_config)
    
    latency = metrics.speed["inference"]
    fps = 1000 / latency if latency > 0 else 0.0
    
    return {
        "model" : path.name,
        "Precision" : metrics.box.mp,
        "Recall" : metrics.box.mr,
        "mAP50" : metrics.box.map50,
        "mAP50-95" : metrics.box.map,
        "latency_ms" : latency,
        "size_mib" : get_model_size(path),
        "FPS" : fps
        }
    
    
def benchmark_models(models: list [str | Path], eval_config: dict) -> pd.DataFrame:
    """여러 모델의 평가 결과를 하나의 DataFrame으로 반환한다."""
    rows = []
    
    for weights in models:
        benchmark = benchmark_model(weights, eval_config)
        rows.append(benchmark)

    return pd.DataFrame(rows)

def save_benchmark(df: pd.DataFrame, output_path: str | Path) -> Path:
    """벤치마킹 결과를 CSV로 저장하고 경로를 반환한다."""
    path = Path(output_path)
    Path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    return path