def evaluate_model(model, config):
    results = model.val(**config)
    return results

def extract_metrics(results):
    precision = float(results.box.mp)
    recall = float(results.box.mr)
    map50 = float(results.box.map50)
    map75 = float(results.box.map75)
    map50_95 = float(results.box.map)
    
    speed =results.speed
    
    preprocess = float(speed['preprocess'])
    inference = float(speed['inference'])
    postprocess = float(speed['postprocess'])
    
    total_latency = preprocess + inference +postprocess
    fps = 1000.0 / total_latency if total_latency > 0 else 0.0
    
    metrics = {
        "precision": precision,
        "recall": recall,
        "map50": map50,
        "map75": map75,
        "map50_95": map50_95,

        "speed": {
            "preprocess_ms": preprocess,
            "inference_ms": inference,
            "postprocess_ms": postprocess,
            "total_latency_ms": total_latency,
            "estimated_fps": fps
        }
    }

    return metrics