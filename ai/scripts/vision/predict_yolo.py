from ai.src.config import load_config
from ai.src.vision.trainer import load_model
from ai.src.vision.predictor import predict_model

def main():
    config = load_config("ai/configs/vision/predict.yaml")
    model = load_model("ai/models/best.pt")
    results = predict_model(model, config)
    
    return results

if __name__ == "__main__":
    main()