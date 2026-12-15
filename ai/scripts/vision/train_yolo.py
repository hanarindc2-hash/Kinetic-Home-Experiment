from ai.src.config import load_config
from ai.src.vision.trainer import load_model, train_model

def main():
    config = load_config("ai/configs/vision/train.yaml")
    model = load_model("yolo26n.pt")
    results = train_model(model, config)
    
    return results


if __name__ == "__main__":
    main()