"""Offline bundle and dependency integrity regressions."""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "traced-template-fill" / "scripts"))
sys.path.insert(0, str(ROOT / "tools"))
from dilib import _bootstrap as bs
import fetch_vendor as fetch
import build_offline_bundle as bundle


class VendorIntegrityTests(unittest.TestCase):
    def test_source_zip_requires_no_wheel_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = ["--out", tmp, "--tag", "test", "--platform", "source",
                    "--vendor-dir", str(Path(tmp) / "no-vendor-directory")]
            self.assertEqual(bundle.main(args), 0)
            output = Path(tmp) / "traced-template-fill-test-source.zip"
            checksum = f"{hashlib.sha256(output.read_bytes()).hexdigest()}  {output.name}\n".encode("ascii")
            self.assertEqual(output.with_suffix(".zip.sha256").read_bytes(), checksum)
            self.assertEqual((output.parent / "SHA256SUMS-test.txt").read_bytes(), checksum)
            with zipfile.ZipFile(output) as archive:
                paths = [item[len(bundle.TOP) + 1:] for item in archive.namelist()]
                for name in archive.namelist():
                    archive.read(name).decode("utf-8")
        self.assertEqual(paths, sorted(paths))
        self.assertIn("SKILL.md", paths)
        self.assertIn("config/wheels.lock.json", paths)
        self.assertFalse(any(p.startswith(("assets/", "vendor/")) for p in paths))
        self.assertFalse(any(p.endswith(".whl") or p.startswith(("runtime/", "tools/", "tests/", "qa/")) for p in paths))

    def test_source_zip_and_pair_manifest_are_identical_in_lf_and_crlf_checkouts(self):
        releases = []
        license_text = b"License text\r\nPreserve these exact bytes.\r\n"
        with tempfile.TemporaryDirectory() as tmp:
            for style in ("lf", "crlf"):
                checkout = Path(tmp) / style
                skill = checkout / bundle.TOP
                shutil.copytree(bundle.ROOT, skill)
                with patch.object(bundle, "ROOT", str(skill)):
                    for path, _ in list(bundle.source_files()):
                        normalized = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
                        path.write_bytes(normalized if style == "lf" else normalized.replace(b"\n", b"\r\n"))
                    (skill / "LICENSE").write_bytes(license_text)
                    archive, _ = bundle.build(checkout, "same", "source")
                    manifest = bundle.source_manifest()
                    releases.append((Path(archive).read_bytes(), manifest))
                    with zipfile.ZipFile(archive) as zip_file:
                        entries = {n.split("/", 1)[1]: zip_file.read(n) for n in zip_file.namelist()}
                        self.assertEqual(entries.pop("LICENSE"), license_text)
                        for name, data in entries.items():
                            newline = b"\r\n" if name.endswith(".cmd") else b"\n"
                            self.assertEqual(data, data.replace(b"\r\n", b"\n").replace(b"\r", b"\n").replace(b"\n", newline), name)
                        self.assertEqual(json.loads(manifest),
                                         {n.split("/", 1)[1]: hashlib.sha256(zip_file.read(n)).hexdigest()
                                          for n in zip_file.namelist()})
        self.assertEqual(releases[0], releases[1], "Checkout line endings changed the source ZIP or runtime pair")

    def test_platform_dependencies_keep_upstream_and_binary_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            license_file = root / "LICENSE.txt"
            license_file.write_bytes(b"upstream line\r\nsecond line\r\n")
            binary = root / "sample.png"
            binary.write_bytes(b"\x89PNG\r\n\x1a\n\x00")
            originals = [(license_file, "vendor/licenses/original.txt"), (binary, "assets/offline-ocr.png")]
            with patch.object(bundle, "runtime_support", return_value=originals), \
                    patch.object(bundle, "wheel_specs", return_value=[]):
                archive, _ = bundle.build(tmp, "test", "win_amd64", root)
            with zipfile.ZipFile(archive) as zipped:
                for original, name in originals:
                    self.assertEqual(zipped.read(bundle.TOP + "/" + name), original.read_bytes())

    def test_unlisted_files_and_nontext_are_excluded_or_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / bundle.TOP
            shutil.copytree(bundle.ROOT, skill)
            (skill / "scripts/dilib/local_helper.py").write_text("print(1)", encoding="utf-8")
            with patch.object(bundle, "ROOT", str(skill)):
                self.assertNotIn("scripts/dilib/local_helper.py", {rel for _, rel in bundle.source_files()})
                (skill / "scripts/di.py").write_bytes(b"hidden\x00binary")
                with self.assertRaisesRegex(ValueError, "Non-text"):
                    list(bundle.source_files())

    def test_lite_delivery_is_independent_of_skill_code(self):
        if not (Path(fetch.VENDOR) / "py").is_dir():
            self.skipTest("Requires verified wheels")
        with tempfile.TemporaryDirectory() as tmp:
            output, _ = bundle.build(tmp, "test", None)
            with zipfile.ZipFile(output) as archive:
                names = archive.namelist()
                top = bundle.TOP + "-dependencies/"
                self.assertTrue(all(p.startswith(top) for p in names))
                self.assertEqual(sum(p.endswith(".whl") for p in names), 2)
                self.assertIn(top + "SHA256SUMS", names)
                self.assertIn(top + "requirements.txt", names)
                self.assertIn(top + "advisories.json", names)
                self.assertEqual(sum(p.endswith("LICENSE.txt") for p in names), 2)
                self.assertFalse(any(p.endswith(("SKILL.md", ".py")) for p in names))

    def test_pinned_native_wheel_layout_for_each_platform(self):
        self.assertEqual(set(fetch.WHEELS), {"win_amd64", "manylinux_x86_64", "manylinux_aarch64"})
        for tag, packages in fetch.WHEELS.items():
            self.assertEqual(set(packages), {"cffi", "cryptography", "Pillow", "pypdfium2"})
            if not (Path(fetch.VENDOR) / "wheels" / tag).exists():
                continue
            for spec in packages.values():
                name, length, digest, _ = spec
                self.assertTrue(bs.is_good(Path(fetch.VENDOR) / "wheels" / tag / name, length, digest))

    def test_lite_wheels_have_pinned_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("pypdf", "typing_extensions"):
                wheel, size, digest, _ = fetch.PURE_WHEELS[name]
                source = Path(fetch.VENDOR) / "py" / wheel
                if not source.is_file():
                    self.skipTest("Prepare the optional lite inputs with tools/fetch_vendor.py --platform lite")
                self.assertTrue(fetch.is_good(source, size, digest))
                data = bytearray(source.read_bytes())
                data[-1] ^= 1
                changed = Path(tmp) / wheel
                changed.write_bytes(data)
                self.assertFalse(fetch.is_good(changed, size, digest))

    def test_transient_windows_share_denial_does_not_abort_verified_publication(self):
        spec = fetch.PURE_WHEELS["pdfplumber"]
        path = Path(fetch.VENDOR) / "py" / spec[0]
        if not path.exists():
            self.skipTest("Prepare verified wheel inputs")
        rename = bs.os.rename
        denied = PermissionError("Temporary share denial")
        denied.winerror = 5
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            calls = []

            def initially_busy(src, dst):
                calls.append(dst)
                if len(calls) == 1:
                    raise denied
                rename(src, dst)

            with patch.object(bs.os, "rename", side_effect=initially_busy):
                dest = Path(bs._unpack(path, spec, cache))
            self.assertEqual(calls, [bs.fs.storage(dest), bs.fs.storage(dest)])
            self.assertTrue((dest / "pdfplumber/__init__.py").is_file())

    def test_untrusted_wheel_is_rejected_and_modified_cache_restored(self):
        spec = fetch.PURE_WHEELS["pypdf"]
        path = Path(fetch.VENDOR) / "py" / spec[0]
        if not path.exists():
            self.skipTest("Prepare verified wheel inputs")
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "cache"
            dest = Path(bs._unpack(path, spec, cache))
            self.assertEqual(Path(bs._unpack(path, spec, cache)), dest)
            (dest / "unexpected.py").write_text("x=1", encoding="utf-8")
            self.assertEqual(Path(bs._unpack(path, spec, cache)), dest)
            self.assertFalse((dest / "unexpected.py").exists())
            module = dest / "pypdf/__init__.py"
            original = module.read_bytes()
            module.write_bytes(b"#" * module.stat().st_size)
            self.assertEqual(Path(bs._unpack(path, spec, cache)), dest)
            self.assertEqual(module.read_bytes(), original)
            modified = Path(tmp) / path.name
            modified.write_bytes(b"x" * spec[1])
            with self.assertRaises(ValueError):
                bs._unpack(modified, spec, cache)

    def test_download_rejects_insecure_or_external_redirects(self):
        base = "https://files.pythonhosted.org/packages/"
        for url in ("http://files.pythonhosted.org/a", "file:///sample", "https://example.org/a"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                fetch.checked_url(url, {"files.pythonhosted.org"})
        self.assertEqual(fetch.checked_url(base, {"files.pythonhosted.org"}).hostname,
                         "files.pythonhosted.org")
