def predict_model(model, config):
    """Consume the stream so predictions are actually saved without retaining every image."""
    count = boxes = 0
    for result in model.predict(stream=True, **config):
        count += 1
        boxes += len(result.boxes)
    if not count:
        raise ValueError("No images processed")
    return {"images": count, "boxes": boxes}
