"""Check the examples as shipped, including the tools archive selected by Cargo."""
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import tomllib


def cargo(*args, **kwargs):
    return subprocess.run(["cargo", *args], check=True, **kwargs)


info = json.loads(cargo("metadata", "--locked", "--format-version", "1", "--no-deps",
                        stdout=subprocess.PIPE).stdout)
target = Path(info["target_directory"])
version = next(p["version"] for p in info["packages"] if p["name"] == "botd-loop")
cargo("package", "--locked", "--no-verify", "-p", "botd-loop", "-p", "botd-loop-tools")
with tempfile.TemporaryDirectory() as tmp:
    for name in ("botd-loop", "botd-loop-tools"):
        archive = target / "package" / f"{name}-{version}.crate"
        with tarfile.open(archive) as crate:
            crate.extractall(tmp, filter="data")
    root = Path(tmp) / f"botd-loop-{version}"
    lock = tomllib.loads((root / "Cargo.lock").read_text())
    tools = [p for p in lock["package"] if p["name"] == "botd-loop-tools"]
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if len(tools) != 1 or tools[0]["version"] != version or tools[0]["checksum"] != digest:
        raise SystemExit("Packaged example must resolve the matching tools archive")
    print(f"Verified botd-loop-tools {version} archive {digest}", flush=True)
    # Only the extracted copy gets a path override. Its lock file is disposable.
    with (root / "Cargo.toml").open("a") as manifest:
        manifest.write(f'\n[patch.crates-io]\nbotd-loop-tools = {{ path = "../botd-loop-tools-{version}" }}\n')
    cargo("check", "--examples", "--target-dir", target, cwd=root)
