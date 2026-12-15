from ai.src.config import load_config
from ai.src.vision.trainer import load_model
from ai.src.vision.evaluator import evaluate_model

def main():
    config = load_config("ai/configs/vision/evaluate.yaml")
    model = load_model("ai/models/best.pt")
    results = evaluate_model(model, config)
    
    metrics = extract.metrics(results)
    print(metrics)
    
    return results
    
if __name__ == "__main__":
    main()