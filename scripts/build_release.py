"""Build the Windows CLI source release and its SHA-256 checksum."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
TOP_LEVEL = ("README.md", "LICENSE", "CHANGELOG.md", "CONTRIBUTING.md", "THIRD_PARTY_NOTICES.md",
             "requirements.txt", ".gitignore")
SOURCE_DIRS = ("rex_ai", "tests", "docs", "examples", "scripts", "demo", ".github/workflows")
SOURCE_EXTENSIONS = {".py", ".md", ".java", ".c", ".json", ".ps1", ".yml", ".html", ".css", ".js"}


def build(output: Path) -> Path:
    version = runpy.run_path(str(ROOT / "rex_ai" / "__init__.py"))["__version__"]
    name = f"rex-ai-{version}"
    files = [ROOT / file for file in TOP_LEVEL]
    for directory in SOURCE_DIRS:
        source = ROOT / directory
        files.extend(path for path in source.rglob("*") if path.is_file()
                     and path.suffix in SOURCE_EXTENSIONS
                     and not any(part.startswith(".") or part == "__pycache__" for part in path.relative_to(source).parts))
    payload = {}
    for path in sorted(files):
        if path.is_symlink() or path.resolve() != path or not path.is_relative_to(ROOT):
            raise ValueError(f"Release path must be a regular workspace file: {path}")
        payload[path.relative_to(ROOT).as_posix()] = path.read_text(encoding="utf-8").encode("utf-8")
    manifest = {"name": "REX-AI", "version": version,
                "files": {path: sha256(contents).hexdigest() for path, contents in payload.items()}}
    payload["RELEASE_MANIFEST.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f"{name}.zip"
    temporary = archive.with_suffix(".tmp")
    with ZipFile(temporary, "w") as bundle:
        for path, contents in sorted(payload.items()):
            entry = ZipInfo(f"{name}/{path}", date_time=(2000, 1, 1, 0, 0, 0))
            entry.external_attr = 0o100644 << 16
            bundle.writestr(entry, contents, compress_type=ZIP_DEFLATED, compresslevel=9)
    temporary.replace(archive)
    archive.with_suffix(".zip.sha256").write_text(
        f"{sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n", encoding="ascii", newline="\n")
    return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    print(build(parser.parse_args().output.resolve()))
