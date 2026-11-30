# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "open-gopro>=0.22.0",
#     "requests",
# ]
# ///
"""Diff the GoPro's raw camera state before / after changing a setting on the camera.

Usage: uv run scripts/gopro_state_diff.py
Change one setting in the camera menu, press Enter, and the changed IDs are printed.
Repeat as many times as you like; type q + Enter to quit.

The raw /gopro/camera/state JSON is read directly because open-gopro's parser drops
any setting ID it doesn't know (e.g. the undocumented Protune / exposure settings).
"""

import asyncio

import requests
from open_gopro import WiredGoPro
from open_gopro.models.constants import SettingId, StatusId

# Unofficial HERO8/9-era IDs from community reverse engineering, unverified on HERO11
COMMUNITY_SETTINGS = {
    13: "ISO_MAX (community)",
    102: "ISO_MIN (community)",
    114: "PROTUNE (community)",
    115: "WHITE_BALANCE (community)",
    116: "COLOR (community)",
    117: "SHARPNESS (community)",
    118: "EV_COMP (community)",
    145: "SHUTTER (community)",
}


def label(kind: str, identifier: int) -> str:
    id_enum = SettingId if kind == "settings" else StatusId
    try:
        return id_enum(identifier).name
    except ValueError:
        if kind == "settings":
            return COMMUNITY_SETTINGS.get(identifier, "UNKNOWN")
        return "UNKNOWN"


def get_raw_state(base_url: str) -> dict:
    response = requests.get(base_url + "gopro/camera/state", timeout=5)
    response.raise_for_status()
    return response.json()


def print_diff(before: dict, after: dict) -> None:
    changed = False
    for kind in ("settings", "status"):
        keys = sorted(set(before[kind]) | set(after[kind]), key=int)
        for key in keys:
            old, new = before[kind].get(key), after[kind].get(key)
            if old != new:
                changed = True
                print(f"  {kind:<8} {key:>4} {label(kind, int(key)):<32} {old!r} -> {new!r}")
    if not changed:
        print("  (no changes)")


async def main():
    async with WiredGoPro() as gopro:
        while not await gopro.is_ready:
            await asyncio.sleep(0.1)
        print("Connected via USB and ready.")

        # _base_url is private, but it's the only exposed source of the camera's HTTP address
        base_url = gopro._base_url
        before = get_raw_state(base_url)
        while True:
            reply = await asyncio.to_thread(
                input, "\nChange a setting on the camera, then press Enter (q to quit): "
            )
            if reply.strip().lower() == "q":
                break
            after = get_raw_state(base_url)
            print_diff(before, after)
            before = after


if __name__ == "__main__":
    asyncio.run(main())
