"""Offline acceptance on two real, small modules. Never imports the project on the host."""

import os
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import native

SRC = "tools/data_process/standardize/"
TEST = "test/test_standardize/"
PYTEST = [TEST + "test_schema.py", TEST + "test_convert_messages.py"]
FILES = [
    "tools/__init__.py",
    "tools/data_process/__init__.py",
    SRC + "__init__.py",
    SRC + "schema.py",
    SRC + "convert_messages.py",
    TEST + "__init__.py",
    TEST + "fixtures/messages.jsonl",
    *PYTEST,
]
PROJECT = Path(os.environ["TAL_TEST_PROJECT"]).resolve()


def main():
    dest = Path(sys.argv[1]).resolve()
    if not dest.is_relative_to(native.BASE):
        raise ValueError("use a new private evidence directory")
    files = {f: (PROJECT / f).read_text() for f in FILES}
    result = native.run(files, PYTEST, dest)
    assert files == {f: (PROJECT / f).read_text() for f in FILES}
    (dest / "hashes.json").write_text(
        json.dumps(
            {f: hashlib.sha256(s.encode()).hexdigest() for f, s in files.items()},
            indent=2,
        )
    )
    print(result["passed"], result["total"], result["output"][-1050:])
    assert result["ok"] and result["total"] == 17


if __name__ == "__main__":
    main()
