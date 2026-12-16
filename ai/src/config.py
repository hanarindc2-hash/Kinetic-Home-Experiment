"""All relative paths in Vision configs are relative to the repository root."""
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[2]
VISION = ROOT / "ai/configs/vision"


def resolve(path):
    return (ROOT / Path(path).expanduser()).resolve()


class UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        keys = [self.construct_object(k) for k, _ in node.value]
        if len(keys) != len(set(keys)):
            raise ValueError(f"Duplicate YAML key near {node.start_mark}")
        return super().construct_mapping(node, deep=deep)


def load_config(config_path):
    path = resolve(config_path)
    with path.open(encoding="utf-8") as f:
        data = yaml.load(f, Loader=UniqueLoader)
    if not isinstance(data, dict):
        raise TypeError(f"Expected a mapping in {path}")
    return data
