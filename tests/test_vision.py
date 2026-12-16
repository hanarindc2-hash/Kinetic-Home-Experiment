"""Offline regression tests. No downloads or model checkpoints required."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from ai.src.config import VISION, load_config
from ai.src.vision.benchmarks import NAMES, box, prepare
from ai.src.vision.evaluator import extract_metrics
from ai.src.vision.predictor import predict_model
from ai.src.vision.runner import device
from ai.src.vision.validation import check_model, inspect_split


class VisionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.dest = self.base / "benchmark"

    def write(self, name, text):
        f = self.base / name
        f.parent.mkdir(exist_ok=True, parents=True)
        f.write_text(text)
        return f

    def test_yaml(self):
        for f in VISION.rglob("*.yaml"):
            self.assertTrue(load_config(f))
        for f in (VISION / "datasets").glob("*.yaml"):
            spec = load_config(f)
            self.assertEqual(spec["names"], NAMES)
            self.assertEqual(list(NAMES), list(range(80)))
            self.assertFalse(Path(spec["path"]).is_absolute())

    def test_duplicate_keys(self):
        with self.assertRaises(ValueError):
            load_config(self.write("broken.yaml", "batch: 8\nbatch: 1\n"))

    def test_invalid_labels(self):
        for line in ("0 0 0 nan 1", "80 0 0 1 1", "5 0 0 0 1", "1 2 3"):
            with self.assertRaises(ValueError):
                box(line, NAMES)

    def test_home(self):
        self.write("HomeObjects-3K.yaml", "names: [bed, sofa, chair, table, lamp, tv, laptop, wardrobe, window, door, potted plant, photo frame]")
        self.write("images/val/a.jpg", "fixture")
        self.write("labels/val/a.txt", "0 .5 .5 .3 .3\n3 .5 .5 .4 .4\n")
        self.write("images/val/b.jpg", "fixture")
        self.write("labels/val/b.txt", "4 .5 .5 .3 .3\n")
        prepare("homeobjects", source=self.base, destination=self.dest, dry_run=True)
        self.assertFalse(self.dest.exists())
        prepare("homeobjects", source=self.base, destination=self.dest)
        self.assertEqual((self.dest / "labels/val/a.txt").read_text(), "59 0.5 0.5 0.3 0.3\n")
        self.assertEqual((self.dest / "labels/val/b.txt").read_text(), "")
        self.assertEqual(json.loads((self.dest / "manifest.json").read_text())["boxes"], 1)
        with self.assertRaises(FileExistsError):
            prepare("homeobjects", source=self.base, destination=self.dest)

    def test_open(self):
        for k in "abc":
            self.write(f"data/{k}.jpg", "fixture")
        self.write("metadata/classes.csv", "/chair,Chair\n")
        self.write("labels/detections.csv",
                   "ImageID,LabelName,Confidence,XMin,XMax,YMin,YMax,IsGroupOf,IsDepiction,IsInside\n"
                   "a,/chair,1,0.2,0.6,0.1,0.9,0,0,0\n"
                   "b,/chair,1,0.2,0.6,0.1,0.9,0,0,0\n"
                   "b,/chair,1,0.2,0.6,0.1,0.9,1,0,0\n")
        result = prepare("openimages", "chair", source=self.base, destination=self.dest)
        self.assertEqual(result["images"], 1)
        self.assertEqual((self.dest / "labels/val/a.txt").read_text(), "56 0.4 0.5 0.4 0.8\n")

    def test_missing_split_or_label(self):
        cfg = dict(path=str(self.base), val="images/val", names=NAMES)
        self.write("images/val/1.jpg", "fixture")
        for split in ("test", "val"):
            with self.assertRaises(ValueError):
                inspect_split(cfg, split, [56], "homeobjects")

    def test_coco_backgrounds(self):
        for i in (1, 2):
            self.write(f"images/val2017/{i}.jpg", "fixture")
        self.write("labels/val2017/1.txt", "0 .5 .5 .5 .5")
        cfg = dict(path=str(self.base), val="images/val2017", names=NAMES)
        meta = {"images": [{"file_name": "2.jpg", "id": 2}], "annotations": []}
        f = self.write("annotations/instances_val2017.json", json.dumps(meta))
        self.assertEqual(inspect_split(cfg, "val", NAMES, "coco")["missing_verified"], 1)
        meta["annotations"].append({"image_id": 2})
        f.write_text(json.dumps(meta))
        with self.assertRaises(ValueError):
            inspect_split(cfg, "val", NAMES, "coco")

    def test_wrong_classes(self):
        with self.assertRaises(ValueError):
            check_model(SimpleNamespace(names={0: "bed"}), NAMES)

    def test_stream(self):
        m = Mock()
        m.predict.return_value = iter([SimpleNamespace(boxes=[1, 2]), SimpleNamespace(boxes=[])])
        self.assertEqual(predict_model(m, {}), {"images": 2, "boxes": 2})
        m.predict.assert_called_once_with(stream=True)

    def test_device(self):
        torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False, device_count=lambda: 0))
        self.assertEqual(device("auto", torch), "cpu")
        with self.assertRaises(ValueError):
            device(0, torch)

    def test_metrics(self):
        result = SimpleNamespace(box=SimpleNamespace(mp=.5, mr=.2, map50=.6, map75=.3, map=.4),
                                 speed=dict(preprocess=2, inference=7, postprocess=1))
        self.assertEqual(extract_metrics(result)["speed"]["estimated_fps"], 100)
