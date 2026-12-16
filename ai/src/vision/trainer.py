from ultralytics import YOLO

def load_model(weights = "yolo26n.pt"):
    model = YOLO(weights)
    return model

def train_model(model, config):
    results = model.train(**config)
    return results
