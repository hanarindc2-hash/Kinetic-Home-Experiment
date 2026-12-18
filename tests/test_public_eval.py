"""Offline tests for public val/test preparation and benchmark CLI."""
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ai.src.config import load_config, resolve
from ai.src.vision.benchmarks import NAMES, dataset_file
from ai.src.vision.coco_holdout import prepare, select_splits
from ai.src.vision.model_benchmark import benchmark_model, save_benchmark
from ai.src.vision.validation import dataset
from ai.scripts.vision.benchmark_yolo import main as benchmark_main


class PublicEvalTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "raw"
        self.dest = self.root / "prepared"
        self.source.mkdir()
        # Sparse COCO IDs intentionally differ from the YOLO IDs.
        records = [{"id": i, "file_name": f"{i:012d}.jpg", "width": 100,
                    "height": 100} for i in range(1, 11)]
        categories = [{"id": i * 2 + 1, "name": n} for i, n in NAMES.items()]
        anns = [{"image_id": i, "category_id": 113, "bbox": [10, 20, 40, 60],
                 "iscrowd": 0} for i in range(1, 11)]
        anns += [{"image_id": 1, "category_id": 113, "bbox": [0, 0, 10, 10],
                  "iscrowd": 1}]
        meta = {"images": records, "categories": categories, "annotations": anns}
        with zipfile.ZipFile(self.source / "annotations_trainval2017.zip", "w") as z:
            z.writestr("annotations/instances_val2017.json", json.dumps(meta))
        with zipfile.ZipFile(self.source / "val2017.zip", "w") as z:
            for r in records:
                z.writestr("val2017/" + r["file_name"], b"fixture")
        self.weights = self.root / "model.pt"
        self.weights.write_bytes(b"fixture")

    def test_prepare_and_manifest(self):
        report = prepare(self.source, self.dest)
        self.assertEqual(report["splits"]["val"]["images"], 8)
        self.assertEqual(report["splits"]["test"]["images"], 2)
        self.assertEqual(report["ignored_crowd"], 1)
        train = self.dest / "images/train"
        self.assertFalse(train.exists())
        val = {p.stem for p in (self.dest / "images/val").iterdir()}
        test = {p.stem for p in (self.dest / "images/test").iterdir()}
        self.assertFalse(val & test)
        self.assertEqual(len(val | test), 10)
        for p in (self.dest / "labels").rglob("*.txt"):
            self.assertEqual(p.read_text(), "56 0.3 0.5 0.4 0.6\n")
        with self.assertRaises(FileExistsError):
            prepare(self.source, self.dest)
        spec = load_config(dataset_file("coco_holdout"))
        args = SimpleNamespace(dataset="coco_holdout", open_class="chair")
        with patch("ai.src.vision.validation.resolve", side_effect=lambda p:
                   self.dest if str(p) == spec["path"] else resolve(p)):
            for split in ("val", "test"):
                kind, _, data = dataset({"split": split, "data": str(dataset_file("coco_holdout"))}, args)
                self.assertEqual(kind, "coco_holdout")
                self.assertEqual(data[split]["per_class"], report["splits"][split]["per_class"])
            duplicate = next((self.dest / "images/val").iterdir())
            (self.dest / "images/test" / duplicate.name).write_bytes(b"fixture")
            with self.assertRaisesRegex(ValueError, "overlap"):
                dataset({"split": "test"}, args)

    def test_deterministic(self):
        a = select_splits(range(20), 42, .2, 10)
        self.assertEqual(a, select_splits(range(20), 42, .2, 10))
        self.assertEqual([len(a["val"]), len(a["test"])], [8, 2])
        self.assertNotEqual(a, select_splits(range(20), 43, .2, 10))

    def test_invalid_fraction(self):
        with self.assertRaises(ValueError):
            select_splits(range(20), 42, 1)

    def test_wrong_model_before_inference(self):
        model = Mock(task="detect", names={0: "bag", 1: "watch", 2: "glasses"})
        with patch.dict(sys.modules, {"ultralytics": SimpleNamespace(YOLO=lambda _: model)}):
            with self.assertRaisesRegex(ValueError, "class IDs"):
                benchmark_model(self.weights, {}, names=NAMES)
            model.val.assert_not_called()

    def test_benchmark_check_without_gpu(self):
        spec = {"names": NAMES}
        report = {"test": {"per_class": {"chair": 1}}}
        with patch("ai.scripts.vision.benchmark_yolo.dataset", return_value=("coco_holdout", spec, report)) as d:
            with patch.object(sys, "argv", ["benchmark_yolo", "--dataset", "coco_holdout",
                                           "--split", "test", "--model", str(self.weights), "--check"]):
                benchmark_main()
            self.assertEqual(d.call_args.args[0]["split"], "test")

    def test_save_csv_path(self):
        csv = self.root / "new" / "benchmark.csv"
        frame = Mock()
        self.assertEqual(save_benchmark(frame, csv), csv)
        self.assertTrue(csv.parent.is_dir())
        frame.to_csv.assert_called_once_with(csv, index=False)


if __name__ == "__main__":
    unittest.main()
