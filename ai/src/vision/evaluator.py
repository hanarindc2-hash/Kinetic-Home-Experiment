def evaluate_model(model, config):
    return model.val(**config)


def extract_metrics(results):
    box = results.box
    speed = {key + "_ms": float(results.speed[key]) for key in ("preprocess", "inference", "postprocess")}
    total = sum(speed.values())
    speed.update(total_latency_ms=total, estimated_fps=1000 / total if total > 0 else None)
    return {
        "precision": float(box.mp), "recall": float(box.mr),
        "map50": float(box.map50), "map75": float(box.map75),
        "map50_95": float(box.map), "speed": speed,
    }
