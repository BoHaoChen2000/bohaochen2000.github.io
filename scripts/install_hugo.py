#!/usr/bin/env python3
"""Install the checksum-verified Hugo binary inside this project. Python 3.9+."""
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    spec = json.loads((ROOT / "tools.lock.json").read_text())["hugo"]
    version = spec["version"]
    system, machine = platform.system(), platform.machine().lower()
    key = "darwin-universal" if system == "Darwin" else {
        ("Linux", "x86_64"): "linux-amd64",
        ("Linux", "aarch64"): "linux-arm64",
        ("Linux", "arm64"): "linux-arm64",
    }.get((system, machine))
    if key not in spec["archives"]:
        raise SystemExit("Supported: macOS, Linux amd64/arm64. On Windows use WSL2.")
    target = ROOT / ".tools" / "hugo"
    if target.exists():
        actual = subprocess.check_output([str(target), "version"], text=True)
        if actual.startswith("hugo v" + version + " ") or actual.startswith("hugo v" + version + "-"):
            print(actual.strip())
            return
    cache = ROOT / ".cache" / "downloads"
    cache.mkdir(parents=True, exist_ok=True)
    filename = "hugo_{}_{}.tar.gz".format(version, key)
    archive = cache / filename
    expected = spec["archives"][key]
    if not archive.exists() or hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        url = "https://github.com/gohugoio/hugo/releases/download/v{}/{}".format(version, filename)
        subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error",
                        "--retry", "2", "--max-time", "180", "--output", str(archive), url], check=True)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise SystemExit("SHA-256 mismatch; Hugo was not installed.")
    target.parent.mkdir(exist_ok=True)
    # Extract only known regular files; never extract archive paths or symlinks.
    with tarfile.open(archive, "r:gz") as package:
        for name in ("hugo", "LICENSE", "README.md"):
            member = package.getmember(name)
            if not member.isfile():
                raise SystemExit("Unexpected archive member: " + name)
            (target.parent / name).write_bytes(package.extractfile(member).read())
    os.chmod(target, 0o755)
    subprocess.run([str(target), "version"], check=True)


if __name__ == "__main__":
    main()
