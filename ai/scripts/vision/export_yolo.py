from ai.src.config import load_config
from ai.src.vision.trainer import load_model
from ai.src.vision.exporter import export_model

def main():
    config = load_config("ai/configs/vision/export.yaml")
    model = load_model("ai/models/best.pt")
    export_path = export_model(model, config)
    
    print(export_path)
    
    return export_path

if __name__ == "__main__":
    main()