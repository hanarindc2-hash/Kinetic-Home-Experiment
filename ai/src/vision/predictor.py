from ultralytics import YOLO
from pathlib import Path


def predict_model(model, config):
    results = model.predict(**config)
    return results