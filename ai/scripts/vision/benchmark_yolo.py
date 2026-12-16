import argparse

from pathlib import Path
from ai.src.config import load_config
from ai.src.vision.model_benchmark import (
    benchmark_models,
    save_benchmark,
)


def main():
    parser = argparse.ArgumentParser()
    
    parser.add_argument("--config", default="ai/config/vision/benchmark.yaml")
    args = parser.parse_args()

    config = load_config(args.config)

    model_dir = Path("ai/models")
    models = [Path(model["weights"]) for model in config["models"]]
    
    if not models:
        raise FileNotFoundError(f"No model weights found in {model_dir}")
    
    eval_config = {key: value for key, value in config.items() if key not in ("models", "project", "name")}

    df = benchmark_models(models, eval_config)
    output_dir = Path(config["project"] / config["name"])
    save_benchmark(df, output_dir)


if __name__ == "__main__":
    main()