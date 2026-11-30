"""Verify the REX-AI source archive and its file manifest."""

import argparse
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
from zipfile import ZipFile


def verify(archive: Path) -> int:
    checksum = archive.with_suffix(".zip.sha256").read_text(encoding="ascii").split()
    if checksum != [sha256(archive.read_bytes()).hexdigest(), archive.name]:
        raise ValueError("Release checksum mismatch.")
    prefix = archive.stem + "/"
    manifest_name = prefix + "RELEASE_MANIFEST.json"
    with ZipFile(archive) as bundle:
        manifest = json.loads(bundle.read(manifest_name))
        if manifest["name"] != "REX-AI" or prefix != f"rex-ai-{manifest['version']}/":
            raise ValueError("Release identity mismatch.")
        expected = {prefix + name for name in manifest["files"]} | {manifest_name}
        if len(bundle.namelist()) != len(expected) or set(bundle.namelist()) != expected:
            raise ValueError("Archive file list differs from the manifest.")
        for name, checksum in manifest["files"].items():
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
                raise ValueError(f"Unsafe archive path: {name}")
            if not {"runs", ".git", ".venv", "__pycache__"}.isdisjoint(path.parts):
                raise ValueError(f"Local runtime state in archive: {name}")
            if sha256(bundle.read(prefix + name)).hexdigest() != checksum:
                raise ValueError(f"Manifest checksum mismatch: {name}")
    return len(manifest["files"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    print(f"Verified {verify(parser.parse_args().archive)} release files.")
