from pathlib import Path
import sys
import argparse

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from ai.src.vision.benchmarks import prepare

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["homeobjects", "openimages"])
    parser.add_argument("--open-class", default="chair")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    prepare(args.kind, args.open_class, args.dry_run)
