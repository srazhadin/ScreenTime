"""
Application version metadata and semantic version comparison helpers.
"""

import re

APP_VERSION = "4.4.1"


def parse_version(ver: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(ver or ""))]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:4])


def is_newer_version(remote_ver: str, local_ver: str = APP_VERSION) -> bool:
    if not remote_ver:
        return False
    return parse_version(remote_ver) > parse_version(local_ver)
