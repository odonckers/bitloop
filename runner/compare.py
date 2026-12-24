"""Compare complete JSONL bytes against an exported, pinned reference tree."""
import argparse
from pathlib import Path
import subprocess


def compare(binary, case):
    expected = (case / "trace.jsonl").read_bytes()
    result = subprocess.run([binary], input=(case / "input.json").read_bytes(),
                            capture_output=True, check=True, timeout=10)
    actual = result.stdout
    if actual != expected:
        pos = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                   min(len(actual), len(expected)))
        raise SystemExit(f"{case.name} differs at byte {pos}\n"
                         f"expected {expected[pos:pos + 100]!r}\n"
                         f"received {actual[pos:pos + 100]!r}")
    print(f"{case.name} matched {len(actual)} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("reference", type=Path)
    args = parser.parse_args()
    for name in ("read", "edit", "test", "stop", "denied", "last"):
        compare(args.binary.resolve(), args.reference / name)
