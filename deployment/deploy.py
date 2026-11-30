#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Deploy the files listed in targets.yaml. Usage: uv run deployment/deploy.py"""
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
# Must not contain any name that a `pkill -f` pattern in targets.yaml matches.
STAGE = "/tmp/deploy-staging"

cfg = yaml.safe_load((HERE / "targets.yaml").read_text())
dest = cfg["destination"]

# Build one remote script so everything runs in a single ssh session
# (at most one sudo password prompt).
lines = ["set -e"]
sources = []
for t in cfg["targets"]:
    src = REPO / t["source_file"]
    if not src.is_file():
        sys.exit(f"missing source for '{t['name']}': {src}")
    sources.append(src)
    mode = oct(src.stat().st_mode & 0o777)[2:]  # keep local permission bits
    lines.append(f"echo {shlex.quote('==> ' + t['name'])}")
    if pre := t.get("pre_commands"):
        # Allowed to fail: nothing to stop/kill on a first deploy.
        lines.append(f"{{ {pre}; }} || true")
    # Destinations are root-owned, so stage in /tmp and install with sudo.
    lines.append(
        f"sudo install -m {mode} {STAGE}/{src.name} {shlex.quote(t['deployment_target'])}"
    )
    if post := t.get("post_commands"):
        lines.append(post)
lines.append(f"rm -rf {STAGE}")

with tempfile.TemporaryDirectory() as tmp:
    script = Path(tmp) / "run.sh"
    script.write_text("\n".join(lines) + "\n")
    subprocess.run(["ssh", dest, f"mkdir -p {STAGE}"], check=True)
    subprocess.run(["scp", *sources, script, f"{dest}:{STAGE}/"], check=True)

sys.exit(subprocess.run(["ssh", "-t", dest, f"bash {STAGE}/run.sh"]).returncode)
