from pathlib import Path
import shutil
import tempfile


def export_model(weights, config, output):
    """Isolate ONNX export so an older ONNX next to the checkpoint is never replaced."""
    from ai.src.vision.trainer import load_model
    with tempfile.TemporaryDirectory(dir=output) as d:
        local = Path(d) / weights.name
        shutil.copyfile(weights, local)
        result = Path(load_model(local).export(**config)).resolve()
        if result.parent != local.parent or result.suffix != ".onnx":
            raise ValueError(f"Unexpected export location: {result}")
        import onnx
        onnx.checker.check_model(str(result))
        for item in local.parent.iterdir():
            if item != local and item.is_file():
                shutil.move(str(item), output / item.name)
        return output / result.name
