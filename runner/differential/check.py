"""Compare the native Heme runner with a clean, pinned OpenCode checkout."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
FORK = "1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac"
REFERENCE = "5b75f284d622fc70b12a3e6889317ff896b01575"
INPUTS = {
    "original.json": "50ebc9a98d3e3b420ccf0d746c9ae479b342f6a11cbf746a391cff14e7045415",
    "input.json": "4c4ddb45ac1e69a637a2e4c78ffb4266d54e35512a5707d7e35c7e7fee51164f",
}
MISSING = {
    "metadataKey": {"min-native", "native-start", "native-delta", "native-end",
                    "native-finish", "native-reason", "native-host", "native-unrelated"},
    "snapshotReady": {"cancel-0", "snap-pending", "snap-complete"},
}


def equal(name, actual, expected):
    if actual == expected:
        return
    offset = next((i for i, pair in enumerate(zip(actual, expected)) if pair[0] != pair[1]),
                  min(len(actual), len(expected)))
    raise ValueError(f"{name} byte {offset}: Blood {actual[offset:offset+90]!r}, "
                     f"OpenCode {expected[offset:offset+90]!r}")


def compare(binary, cases, cwd):
    paths = sorted(cases.glob("*/input.json"))
    if len(paths) != 202:
        raise ValueError(f"expected 202 cases, found {len(paths)}")
    for file, expected in INPUTS.items():
        digest = hashlib.sha256()
        for path in paths:
            digest.update(path.with_name(file).read_bytes())
        if digest.hexdigest() != expected:
            raise ValueError(f"{file} corpus changed: {digest.hexdigest()}")
    rejected = set()
    for path in paths:
        name = path.parent.name
        original = path.with_name("original.json").read_bytes()
        measured = path.read_bytes()
        tape = json.loads(measured)
        if tape.pop("metadataKey") != "openai":
            raise ValueError(f"{name}: wrong fixture model")
        ready = tape.pop("snapshotReady", None)
        if tape.get("streamInterrupted") and ready != (name not in {"cancel-0", "snap-pending"}):
            raise ValueError(f"{name}: unexpected snapshot timing")
        if tape != json.loads(original):
            raise ValueError(f"{name}: observations changed the original tape")
        for mode, data in [("measured", measured), ("original", original)]:
            result = subprocess.run([binary], input=data, capture_output=True, cwd=cwd,
                                    env={}, timeout=10)
            missing = next((key for key, names in MISSING.items() if name in names), None)
            if mode == "original" and missing:
                if result.returncode != 1 or result.stdout or missing.encode() not in result.stderr:
                    raise ValueError(f"{name}: expected explicit rejection for missing {missing}")
                rejected.add(name)
                continue
            if result.returncode:
                raise ValueError(f"{name} {mode}: {result.stderr!r}")
            equal(f"{name} {mode}", result.stdout, path.with_name("trace.jsonl").read_bytes())
    if rejected != set.union(*MISSING.values()):
        raise ValueError("missing negative cases")
    print("202/202 measured exact, 191/202 original exact, 8 metadataKey and 3 snapshotReady rejections")


def prepare(source, work, session=False):
    core = source / "packages/core"
    target = work / "packages/core"
    target.mkdir(parents=True)
    links = [] if session else ["node_modules", "src", "package.json", "../ai"]
    for path in links:
        (target / path).symlink_to((core / path).resolve())
    files = ["permissions.mjs"]
    if session:
        files.extend(["turn.ts", "fixture.py", "stop/input.json"])
    for file in files:
        data = subprocess.check_output(
            ["git", "show", f"{REFERENCE}:compatibility/opencode/{file}"], cwd=os.getenv("HEME_REFERENCE", HERE))
        dest = target / file
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(data)
    return target


def capture(source, work, env):
    target = prepare(source, work)
    for file in ("cases.mjs", "oracle.mjs"):
        shutil.copy(HERE / file, target)
    out = work / "cases"
    out.mkdir()
    (work / "value.js").write_text("export default 1\n")
    subprocess.run(["bun", "--no-install", "run", "oracle.mjs"], cwd=target,
                   env={**env, "OUT": str(out)}, timeout=120, check=True)
    return out


def build(work, session):
    package = work / "runner"
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "*.blood"], cwd=HERE.parent)
    for path in os.fsdecode(tracked).split("\0"):
        src = HERE.parent / path
        if not path or src.stem == "tests" or src.stem.endswith(("_test", "_tests")):
            continue
        dest = package / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, dest)
    cmd = ["blood", "build"]
    if session:
        shutil.copy(HERE.parent / "outer/session_main.blood.txt", package / "outer/session_main.blood")
        cmd.append("runner.outer.main")
    binary = work / "native"
    subprocess.run([*cmd, "-o", binary], cwd=package, check=True)
    return binary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fork", type=Path)
    parser.add_argument("--reasoning", action="store_true", help="run the separate full-session regression")
    args = parser.parse_args()
    source = args.fork.resolve()
    for cmd, expected in [
        (["git", "rev-parse", "HEAD"], FORK),
        (["git", "status", "--porcelain"], ""),
        (["bun", "--version"], "1.4.4"),
    ]:
        if subprocess.check_output(cmd, cwd=source, text=True).strip() != expected:
            raise ValueError(f"check failed: {cmd}, expected {expected!r}")
    if not subprocess.check_output(["blood", "--version"]).startswith(b"blood 0.0.22 "):
        raise ValueError("requires Blood 0.0.22")
    if (source / "LICENSE").read_bytes() != (HERE.parent / "LICENSE.opencode").read_bytes():
        raise ValueError("OpenCode license changed")
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch).resolve()
        empty = work / "empty"
        empty.mkdir()
        binary = build(work, args.reasoning)
        env = {"PATH": os.environ["PATH"], "HOME": str(work), "TMPDIR": str(work)}
        if args.reasoning:
            from reasoning import compare_session
            compare_session(binary, source, prepare(source, work, True), env, empty, equal)
        else:
            compare(binary, capture(source, work, env), empty)


if __name__ == "__main__":
    main()
