"""1.4.1: OCR regions run on worker threads; the parsed model is identical to the serial schedule."""
import hashlib
import json
import os
import random
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "traced-template-fill" / "scripts"))
from dilib import _bootstrap, child_process, pdf_ocr, pdf_reader
from dilib.common import DIError
from pdf_samples import make_pdf, make_scan

try:
    _bootstrap.activate_vendor()
    import pdfplumber  # noqa: F401
    import pypdfium2  # noqa: F401
    PDF_STACK = True
except ImportError:
    PDF_STACK = False


def make_many(path, pages=6):
    """Pages with one to three scanned regions, some beside native text, one text-only page."""
    spots = ["q 120 0 0 60 20 230 cm /Im Do Q", "q 160 0 0 70 200 120 cm /Im Do Q", "q 90 0 0 40 40 20 cm /Im Do Q"]
    content = []
    for index in range(pages):
        commands = "\n".join(spots[:1 + index % 3])
        if index % 2:
            commands += "\nBT /F1 11 Tf 12 300 Td (Native line on page %d) Tj ET" % (index + 1)
        content.append((commands, ""))
    content.append(("BT /F1 18 Tf 12 240 Td (Native content only) Tj ET", ""))
    make_pdf(path, content, with_image=True)


def fake_lines(image, fail_on=()):
    """Deterministic lines derived from the pixels; random delays shuffle completion order."""
    time.sleep(random.uniform(0, 0.02))
    digest = hashlib.sha256(image.convert("L").tobytes()).hexdigest()
    if digest[:2] in fail_on:
        raise ValueError("recognizer failed for %s" % digest[:6])
    if digest[2] in "0123":
        return []
    w, h = image.size
    words = [{"text": digest[:5], "confidence": 91.0, "bbox": [2, 2, w // 3, h // 4]},
             {"text": "1.%s" % digest[5:8], "confidence": 62.5, "bbox": [w // 3 + 4, 2, w - 3, h // 4]}]
    return [{"text": " ".join(x["text"] for x in words), "bbox": [2, 2, w - 3, h // 4], "confidence": 62.5,
             "numeric_warnings": [{"text": words[1]["text"], "confidence": 62.5}], "text_warnings": [],
             "words": words}]


@unittest.skipUnless(PDF_STACK, "pdfplumber and pypdfium2")
class ParallelScheduleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def parse(self, path, workers, recognizer, media=False):
        options = {"available": True, "hint": "", "dpi": 300, "workers": workers}
        media_dir = str(self.root / ("media-%d" % workers)) if media else None
        with patch("dilib.pdf_reader.recognize_image", recognizer):
            model = pdf_reader.read_layout(str(path), media_dir, options)
        text = json.dumps(model, ensure_ascii=False, sort_keys=True)
        return text.replace("media-%d" % workers, "media-N")

    def test_every_worker_count_gives_the_serial_model(self):
        for maker in (make_scan, make_many):
            path = self.root / (maker.__name__ + ".pdf")
            maker(path)
            for media in (False, True):
                for fail_on in ((), ("0", "1", "2", "3", "4", "5", "6", "7")):
                    recognizer = lambda image, options: fake_lines(image, tuple(f + c for f in fail_on for c in "0123456789abcdef"))
                    serial = self.parse(path, 1, recognizer, media)
                    for workers in (2, 4):
                        with self.subTest(pdf=maker.__name__, media=media, failing=bool(fail_on), workers=workers):
                            self.assertEqual(self.parse(path, workers, recognizer, media), serial)

    def test_all_regions_failing_matches_serial(self):
        path = self.root / "many.pdf"
        make_many(path)

        def broken(image, options):
            time.sleep(random.uniform(0, 0.01))
            raise ValueError("Tesseract (1) failed")
        self.assertEqual(self.parse(path, 4, broken), self.parse(path, 1, broken))

    def test_rendered_regions_waiting_for_ocr_are_bounded(self):
        path = self.root / "many.pdf"
        make_many(path, pages=8)
        state = {"open": 0, "peak": 0}
        lock = threading.Lock()
        crop = pdf_reader._Renderer.crop

        def counting_crop(renderer, *args):
            with lock:
                state["open"] += 1
                state["peak"] = max(state["peak"], state["open"])
            return crop(renderer, *args)

        def slow(image, options):
            time.sleep(0.03)
            with lock:
                state["open"] -= 1
            return []
        with patch.object(pdf_reader._Renderer, "crop", counting_crop):
            self.parse(path, 2, slow)
        self.assertLessEqual(state["peak"], 2 * 2 + 1)

    def test_parallel_children_get_one_openmp_thread_unless_user_chose(self):
        seen = []

        def record(image, options):
            seen.append(options.get("ocr_threads"))
            return []
        path = self.root / "scan.pdf"
        make_scan(path)
        self.parse(path, 2, record)
        self.parse(path, 1, record)
        self.assertEqual(seen, [1, 1, None, None])
        with patch.dict(os.environ, {"OMP_THREAD_LIMIT": "3"}):
            env = child_process.child_environment(ocr=True, env_defaults={"OMP_THREAD_LIMIT": "1"})
        self.assertEqual(env["OMP_THREAD_LIMIT"], "3")
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OMP_THREAD_LIMIT", None)
            env = child_process.child_environment(ocr=True, env_defaults={"OMP_THREAD_LIMIT": "1"})
        self.assertEqual(env["OMP_THREAD_LIMIT"], "1")


class WorkerSettingTests(unittest.TestCase):
    def test_default_leaves_one_cpu_and_caps_at_four(self):
        self.assertEqual([pdf_ocr.default_ocr_workers(n) for n in (1, 2, 3, 5, 64)], [1, 1, 2, 4, 4])

    def test_explicit_values_and_errors(self):
        for raw, expected in (("1", 1), (" 3 ", 3), ("16", 16)):
            with self.subTest(raw=raw), patch.dict(os.environ, DI_OCR_WORKERS=raw):
                self.assertEqual(pdf_ocr.ocr_workers(), expected)
        for raw in ("abc", "0", "-2", "17", "2.5"):
            with self.subTest(raw=raw), patch.dict(os.environ, DI_OCR_WORKERS=raw), \
                    self.assertRaisesRegex(DIError, "DI_OCR_WORKERS"):
                pdf_ocr.ocr_workers()

    def test_worker_count_never_changes_the_cache_signature(self):
        signatures = set()
        for raw in ("1", "4"):
            with patch.dict(os.environ, DI_OCR_WORKERS=raw):
                hint = _bootstrap.ocr_hint()
            self.assertEqual(hint["workers"], int(raw))
            signatures.add(hint["signature"])
        self.assertEqual(len(signatures), 1)

    def test_draft_workers_inherit_the_setting(self):
        with patch.dict(os.environ, DI_OCR_WORKERS="2"):
            self.assertEqual(child_process.child_environment(worker=True)["DI_OCR_WORKERS"], "2")


if __name__ == "__main__":
    unittest.main()
