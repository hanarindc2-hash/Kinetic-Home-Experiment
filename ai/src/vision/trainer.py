from ultralytics import YOLO


def load_model(weights):
    return YOLO(str(weights))


def train_model(model, config):
    return model.train(**config)
