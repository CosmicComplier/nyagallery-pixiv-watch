"""Only fixed diagnostic codes can cross the plugin/worker boundary."""

import errno
import re
import subprocess

CODES = {
    "anonymous",
    "login",
    "denied",
    "rate_limit",
    "network",
    "unavailable",
    "disk",
    "response",
    "incompatible",
    "gallery",
    "artwork",
    "rejected",
}


class WatchError(RuntimeError):
    def __init__(self, code):
        self.code = code if code in CODES else "gallery"
        super().__init__("pixiv-watch/" + self.code)


def classify(error, default="gallery"):
    if isinstance(error, WatchError):
        return error.code
    if isinstance(error, subprocess.TimeoutExpired):
        return "network"
    if getattr(error, "errno", None) == errno.ENOSPC:
        return "disk"
    message = str(error).lower()
    match = re.search(r"pixiv-watch/([a-z_]+)", message)
    if match and match[1] in CODES:
        return match[1]
    if "no space left" in message or "database or disk is full" in message:
        return "disk"
    status = re.search(r"\b(?:http(?: error)?|status)[: =]+(\d{3})\b", message)
    if status:
        if default == "anonymous" and status[1] in ("400", "401", "403"):
            return "anonymous"
        return {
            "401": "login",
            "403": "denied",
            "404": "unavailable",
            "410": "unavailable",
            "429": "rate_limit",
        }.get(status[1], "network")
    if any(part in message for part in ("timed out", "timeout", "connection", "proxy error")):
        return "network"
    return default
