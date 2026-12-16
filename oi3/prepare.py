"""Open Images 3-class subset for kinetic-home. Run from the repository root."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
from pathlib import Path
import re
import shutil
import sys
import time
from urllib.request import urlopen

import yaml
from PIL import Image

BASE = Path(__file__).resolve().parent
NAMES = {0: "bag", 1: "watch", 2: "glasses"}
MAP = {"/m/01940j": 0, "/m/080hkjn": 0, "/m/0gjkl": 1, "/m/0jyfg": 2}
SPLITS = {"train": "train", "val": "validation"}
TARGET = "ai/datasets/vision/custom/kinetic-home"


def read_labels():
    """Open Images XYXY -> YOLO normalized center, width and height."""
    groups = defaultdict(set)
    with (BASE / "boxes.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            split, key = row["split"], row["ImageID"]
            if split not in SPLITS or not re.fullmatch("[0-9a-f]{16}", key):
                raise ValueError(row)
            cls = MAP[row["LabelName"]]
            x, y, X, Y = [float(row[k]) for k in ("XMin", "YMin", "XMax", "YMax")]
            if not (0 <= x < X <= 1 and 0 <= y < Y <= 1):
                raise ValueError(row)
            values = [(x+X)/2, (y+Y)/2, X-x, Y-y]
            groups[split, key].add(f"{cls} " + " ".join(f"{v:.10g}" for v in values))
    if len({key for _, key in groups}) != len(groups):
        raise ValueError("Split overlap")
    for split, n in (("train", 100), ("val", 20)):
        counts = Counter(int(line) for (s, _), rows in groups.items() if s == split
                         for line in {r[0] for r in rows})
        if counts != {0:n, 1:n, 2:n}:
            raise ValueError((split, counts))
    return {k: "".join(row+"\n" for row in sorted(v)) for k, v in groups.items()}


def verify(path):
    with Image.open(path) as im:
        if im.format != "JPEG" or min(im.size) < 10:
            raise ValueError(path)
        im.load()
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(job):
    split, key, dest = job
    url = f"https://open-images-dataset.s3.amazonaws.com/{SPLITS[split]}/{key}.jpg"
    partial = dest.with_suffix(".part")
    for attempt in range(3):
        try:
            if dest.exists():
                return verify(dest)
            if partial.is_symlink():
                raise RuntimeError(f"Unexpected link: {partial}")
            with urlopen(url, timeout=35) as response, partial.open("wb") as f:
                shutil.copyfileobj(response, f)
            digest = verify(partial)
            partial.replace(dest)
            return digest
        except (OSError, ValueError) as error:
            partial.unlink(missing_ok=True)
            if attempt == 2 or dest.exists():
                raise RuntimeError(f"{url} -> {dest}: {error}") from error
            time.sleep(2**attempt)


def validate_existing(target, labels):
    """Allow only placeholders or exact pairs from this selection."""
    jobs = []
    for split in SPLITS:
        for parent, suffix in (("images", ".jpg"), ("labels", ".txt")):
            folder = target / parent / split
            if folder.resolve() != folder.absolute():
                raise ValueError(f"심볼릭 링크 경로는 사용할 수 없습니다: {folder}")
            if not folder.exists():
                continue
            for path in folder.iterdir():
                if path.name == ".gitkeep":
                    continue
                pair = (split, path.stem)
                if path.is_symlink() or not path.is_file() or path.suffix != suffix or pair not in labels:
                    raise FileExistsError(f"다른 데이터가 있습니다. 파일을 변경하지 않았습니다: {path}")
                if parent == "labels" and path.read_text() != labels[pair]:
                    raise FileExistsError(f"기존 라벨과 다릅니다: {path}")
                if parent == "images":
                    jobs.append((split, path.stem, path))
    return jobs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6, choices=range(1, 17))
    parser.add_argument("--dry-run", action="store_true", help="경로, 설정과 라벨만 검사")
    args = parser.parse_args()
    root = Path.cwd()
    specfile = root / "ai/datasets/vision/datasets.yaml"
    if not specfile.is_file():
        raise SystemExit("kinetic-home 저장소 루트에서 실행해 주세요.")
    spec = yaml.safe_load(specfile.read_text(encoding="utf-8"))
    expected = {"path": TARGET, "nc": 3, "names": NAMES, "train":"images/train", "val":"images/val"}
    if any(spec.get(k) != value for k, value in expected.items()):
        raise SystemExit(f"datasets.yaml 설정이 다릅니다. 필요한 설정: {expected}")
    labels = read_labels()
    dest = root / TARGET
    old = validate_existing(dest, labels)
    print(f"대상 {dest} (기존 이미지 {len(old)}장)")
    for split in SPLITS:
        rows = [v for (s, k), v in labels.items() if s == split]
        print(split, len(rows), "images", dict(Counter(NAMES[int(l[0])] for r in rows for l in r.splitlines())))
    if args.dry_run:
        return
    # Cache partial downloads outside the train/val folders for safe retries.
    cache = dest.parent / ".oi3-cache-v1"
    if cache.resolve() != cache.absolute():
        raise ValueError(cache)
    cache.mkdir(parents=True, exist_ok=True)
    jobs = []
    for s, k in labels:
        path = dest / "images" / s / (k + ".jpg")
        jobs.append((s, k, path if path.exists() else cache / (k + ".jpg")))
    with (BASE / "images.sha256").open(encoding="utf-8") as f:
        reference = {key: digest for digest, key in map(str.split, f)}
    seen = set()
    with ThreadPoolExecutor(args.workers) as pool:
        for i, digest in enumerate(pool.map(download, jobs), 1):
            if digest != reference[jobs[i-1][1]]:
                raise ValueError(f"원본과 이미지가 다릅니다: {jobs[i-1][2]}")
            if digest in seen:
                raise ValueError(f"동일한 이미지가 있습니다: {jobs[i-1]}")
            seen.add(digest)
            if i % 20 == 0:
                print(f"검사 완료 {i}/{len(jobs)}", flush=True)
    validate_existing(dest, labels)
    for s, key, path in jobs:
        image = dest / "images" / s / (key + ".jpg")
        label = dest / "labels" / s / (key + ".txt")
        image.parent.mkdir(exist_ok=True, parents=True)
        label.parent.mkdir(exist_ok=True, parents=True)
        if path != image and not image.exists():
            # Same filesystem. Exclusive creation prevents overwriting a file.
            image.hardlink_to(path)
            path.unlink()
        if not label.exists():
            with label.open("x", encoding="utf-8") as f:
                f.write(labels[s, key])
    sys.path.insert(0, str(root))
    from ai.src.vision.validation import dataset
    cfg = {"data": "ai/datasets/vision/datasets.yaml"}
    _, _, report = dataset(cfg, argparse.Namespace(dataset=None), training=True)
    print("프로젝트 데이터 검사 통과", report)


if __name__ == "__main__":
    main()
