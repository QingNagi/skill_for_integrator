"""Prevent new direct filesystem access in the business modules."""
import ast
from pathlib import Path
import unittest


LIB = Path(__file__).resolve().parents[1] / "traced-template-fill" / "scripts" / "dilib"
DIRECT = {
    "open", "ZipFile", "zipfile.ZipFile", "glob.glob", "glob.iglob", "os.open", "os.stat", "os.lstat",
    "os.statvfs", "os.listdir", "os.scandir", "os.walk", "os.mkdir", "os.makedirs", "os.replace",
    "os.rename", "os.unlink", "os.remove", "os.rmdir", "os.readlink", "os.chmod", "os.path.exists",
    "os.path.isfile", "os.path.isdir", "os.path.islink", "os.path.getsize", "os.path.getmtime",
}
PATH_METHODS = {"read_text", "read_bytes", "write_text", "write_bytes", "iterdir", "mkdir", "unlink",
                "rmdir", "touch", "lstat", "stat", "exists", "is_file", "is_dir", "is_symlink", "rglob"}
# Stream operations on an already open archive or document parser.
NON_FILESYSTEM_OPEN = {"archive.open", "z.open", "pkg.open", "pdfplumber.open", "Image.open", "package.open"}


class FileBoundaryTests(unittest.TestCase):
    def test_business_modules_use_filesystem_boundary(self):
        violations = []
        for path in sorted(LIB.glob("*.py")):
            if path.name == "fs.py":
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call):
                    continue
                name = ast.unparse(node.func)
                if name.startswith("fs."):
                    continue
                method = name.rsplit(".", 1)[-1]
                if (name in DIRECT or name.startswith("shutil.")
                        or (name.startswith("tempfile.") and any(arg.arg == "dir" for arg in node.keywords))
                        or method in PATH_METHODS or (method == "resolve" and not node.args)
                        or (method == "open" and name not in NON_FILESYSTEM_OPEN)):
                    violations.append("%s:%s: %s" % (path.name, node.lineno, name))
        self.assertFalse(violations, "\n".join(violations))
