import hashlib
import io
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/offline"))
import local_release


def add_tar_member(archive, name, content):
    member = tarfile.TarInfo(name)
    member.size = len(content)
    archive.addfile(member, io.BytesIO(content))


def linux_runtime(path, manifest):
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w:gz") as archive:
        add_tar_member(archive, "runtime/skill-files.json", manifest)
    with tarfile.open(path, mode="w:gz") as archive:
        add_tar_member(archive, "traced-template-fill/offline-runtime/payload.tar.gz", payload.getvalue())
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_stub(output, version, platform):
    assert platform == "source"
    path = Path(output) / ("traced-template-fill-%s-source.zip" % version)
    path.write_bytes(b"synthetic source archive")


class LocalDeployTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.with_patch(patch.object(local_release.bundle, "build", side_effect=source_stub))
        self.with_patch(patch.object(local_release, "host_arch", return_value="linux-x86_64"))
        self.with_patch(patch.object(local_release, "source_manifest", return_value=b'{"SKILL.md":"same"}\n'))

    def with_patch(self, manager):
        manager.start()
        self.addCleanup(manager.stop)

    def test_explicit_linux_runtime_with_digest_is_paired(self):
        original = self.root / "companion.tar.gz"
        digest = linux_runtime(original, local_release.source_manifest())
        release = self.root / "installation inputs"
        manifest, with_runtime, _ = local_release.ensure(release, "1.4.6", original, digest)
        copied = release / local_release.runtime_archive_name("linux-x86_64")
        self.assertTrue(with_runtime)
        self.assertEqual(copied.read_bytes(), original.read_bytes())
        self.assertIn(digest + "  " + copied.name, manifest.read_text("ascii"))

    def test_explicit_incompatible_linux_runtime_leaves_existing_package(self):
        original = self.root / "companion.tar.gz"
        digest = linux_runtime(original, b"{}\n")
        release = self.root / "release"
        release.mkdir()
        installed = release / local_release.runtime_archive_name("linux-x86_64")
        installed.write_bytes(b"previous package")
        with self.assertRaisesRegex(local_release.LocalReleaseError, "与当前源码不匹配"):
            local_release.ensure(release, "1.4.6", original, digest)
        self.assertEqual(installed.read_bytes(), b"previous package")

    def test_explicit_digest_is_saved_for_a_runtime_already_in_place(self):
        original = self.root / local_release.runtime_archive_name("linux-x86_64")
        digest = linux_runtime(original, local_release.source_manifest())
        _, with_runtime, _ = local_release.ensure(self.root, "1.4.6", original, digest)
        self.assertTrue(with_runtime)
        self.assertTrue(local_release._verify_digest(original))

    def test_formal_release_files_are_unchanged_by_oneclick(self):
        published = self.root / "SHA256SUMS-1.4.6.txt"
        published.write_text("formal digest  deploy.py\n", encoding="ascii")
        source = self.root / "traced-template-fill-1.4.6-source.zip"
        source.write_bytes(b"previous package")
        output, paired, _ = local_release.ensure(self.root, "1.4.6", source_only=True)
        self.assertFalse(paired)
        self.assertEqual(source.read_bytes(), b"previous package")
        self.assertEqual(published.read_text("ascii"), "formal digest  deploy.py\n")
        self.assertEqual(output, self.root / ".oneclick/SHA256SUMS-1.4.6-oneclick.txt")

    def test_version_tag_must_fit_a_filename(self):
        with self.assertRaisesRegex(local_release.LocalReleaseError, "版本标记"):
            local_release.ensure(self.root, "../bad", source_only=True)


if __name__ == "__main__":
    unittest.main()
