"""Download/reuse COCO val2017 and build separate local val/test splits."""
import argparse
from pathlib import Path

from ai.src.vision.coco_holdout import prepare


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--download", action="store_true", help="Allow missing archive downloads")
    p.add_argument("--source", type=Path, help="Existing COCO archive/image directory")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--test-fraction", type=float, default=.2)
    p.add_argument("--max-images", type=int, help="Limit the total selected images (not ZIP size)")
    args = p.parse_args()
    prepare(args.source, download=args.download, seed=args.seed,
            test_fraction=args.test_fraction, max_images=args.max_images)


if __name__ == "__main__":
    main()
