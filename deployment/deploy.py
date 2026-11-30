#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Deploy the files listed in targets.yaml.

Usage:
  uv run deployment/deploy.py              # every destination
  uv run deployment/deploy.py -d jetson    # one destination, by destination_name
"""
import argparse
import hashlib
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


def is_reachable(dest: str) -> bool:
    """One ping, 2 second timeout. dest is "user@host"; only the host is pinged."""
    host = dest.rsplit("@", 1)[-1]
    result = subprocess.run(
        ["ping", "-c", "1", "-W", "2", host],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


def remote_hashes(dest: str, targets: list[dict], sources: list[Path]) -> list[str] | None:
    """sha256 of each target's file as it currently is on dest, in target order.

    "-" stands for a file that is missing (or unreadable without sudo), which
    never equals a real hash, so that file gets copied. Also creates the
    staging directory, to save a separate ssh session. None if ssh failed.
    """
    lines = [f"mkdir -p {STAGE}"]
    for t, src in zip(targets, sources):
        lines.append(f"p={shlex.quote(t['deployment_target'])}")
        # Same rule as `install`: a directory target receives the source's name.
        lines.append(f'[ -d "$p" ] && p="${{p%/}}"/{shlex.quote(src.name)}')
        lines.append('h=$(sha256sum "$p" 2>/dev/null | cut -d" " -f1)')
        lines.append('echo "${h:--}"')
    result = subprocess.run(
        ["ssh", dest, "bash -s"],
        input="\n".join(lines) + "\n",
        stdout=subprocess.PIPE,
        text=True,
    )
    if result.returncode != 0:
        return None
    # Take the tail, in case a remote shell profile prints something first.
    hashes = result.stdout.split()[-len(targets) :] if targets else []
    return hashes if len(hashes) == len(targets) else None


def deploy(deployment: dict) -> str | None:
    """Deploy one destination. Returns None on success, or why it did not happen."""
    dest = deployment["destination"]
    targets = deployment["targets"]

    sources = []
    for t in targets:
        src = REPO / t["source_file"]
        if not src.is_file():
            return f"missing source for '{t['name']}': {src}"
        sources.append(src)

    hashes = remote_hashes(dest, targets, sources)
    if hashes is None:
        return "failed to check remote files"

    # Build one remote script so everything runs in a single ssh session
    # (at most one sudo password prompt).
    lines = ["set -e"]
    changed = []
    for t, src, remote_hash in zip(targets, sources, hashes):
        unchanged = hashlib.sha256(src.read_bytes()).hexdigest() == remote_hash
        mode = oct(src.stat().st_mode & 0o777)[2:]  # keep local permission bits
        lines.append(f"echo {shlex.quote('==> ' + t['name'])}")
        # pre/post commands run even when the copy is skipped: a service
        # stopped by one target is often restarted by another target's post.
        if pre := t.get("pre_commands"):
            # Allowed to fail: nothing to stop/kill on a first deploy.
            lines.append(f"{{ {pre}; }} || true")
        if unchanged:
            lines.append("echo '    unchanged, copy skipped'")
        else:
            changed.append(src)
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
        steps = {
            "copy files": ["scp", *changed, script, f"{dest}:{STAGE}/"],
            "run install script": ["ssh", "-t", dest, f"bash {STAGE}/run.sh"],
        }
        for step, command in steps.items():
            if subprocess.run(command).returncode != 0:
                return f"failed to {step}"
    return None


def main() -> int:
    deployments = yaml.safe_load((HERE / "targets.yaml").read_text())["deployments"]
    names = [d["destination_name"] for d in deployments]

    parser = argparse.ArgumentParser(description="Deploy the files listed in targets.yaml.")
    parser.add_argument(
        "-d",
        "--destination",
        metavar="NAME",
        help=f"deploy only to this destination_name (default: all of {', '.join(names)})",
    )
    args = parser.parse_args()

    if args.destination is not None:
        if args.destination not in names:
            sys.exit(f"unknown destination '{args.destination}', available: {', '.join(names)}")
        deployments = [d for d in deployments if d["destination_name"] == args.destination]

    # Ping every selected destination first. If any is missing, stop before
    # anything is sent or run anywhere.
    unreachable = [d for d in deployments if not is_reachable(d["destination"])]
    if unreachable:
        for d in unreachable:
            print(
                f"!!! no ping response from {d['destination_name']} ({d['destination']})",
                file=sys.stderr,
            )
        print("Nothing deployed.", file=sys.stderr)
        return 1

    # Past this point each destination is independent: one that fails is
    # reported and the rest are still attempted.
    failures = {}
    for deployment in deployments:
        name = deployment["destination_name"]
        print(f"=== {name} ({deployment['destination']})")
        if error := deploy(deployment):
            print(f"!!! {name} not deployed: {error}", file=sys.stderr)
            failures[name] = error
        else:
            print(f"=== {name} done")

    if failures:
        print("\nNot deployed:", file=sys.stderr)
        for name, error in failures.items():
            print(f"  {name}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
