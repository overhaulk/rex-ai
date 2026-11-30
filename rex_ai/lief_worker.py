"""Read PE metadata in a process assigned to a Windows Job Object."""

import json
from pathlib import Path


def main():
    try:
        import lief
    except ImportError:
        return {"error": "Install the V2 dependency with python -m pip install -r requirements.txt."}
    binary = lief.PE.parse(Path("shipping.exe"))
    if binary is None:
        return {"error": "Could not parse the bundled fixture as PE."}
    return {"version": lief.__version__, "machine": binary.header.machine.name,
            "magic": binary.optional_header.magic.name, "image_base": binary.optional_header.imagebase}


if __name__ == "__main__":
    Path("lief-result.json").write_text(json.dumps(main()), encoding="utf-8")
