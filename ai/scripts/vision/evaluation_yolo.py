from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from ai.src.vision.runner import run


def main():
    return run("evaluate")


if __name__ == "__main__":
    main()
