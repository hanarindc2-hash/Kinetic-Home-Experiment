import yaml
from pathlib import Path

def load_config(config_path):
    config_path = Path(config_path)

    if not config_path.is_file():
        raise FileNotFoundError(
            f"Config file not found: {config_path}"
        )
            
    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
        
    if not isinstance(config, dict):
        raise TypeError(
            "Config must be a dictionary."
        )
            
    return config