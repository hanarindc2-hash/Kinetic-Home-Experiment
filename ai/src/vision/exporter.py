from pathlib import Path

def export_model(model, config):
    export_path = model.export(**config)
    return Path(export_path).resolve()
