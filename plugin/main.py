"""NyaGallery v2 entry points."""

import os
import re

from nyagallery_sdk import PluginContext
from watch.pixiv import artwork, bookmarks, settings


def handle_service(ctx: PluginContext, capability, payload):
    if payload.get("ping"):
        return {"ok": True}
    if capability != "service:pixiv-watch":
        raise ValueError("未知服务")
    if payload.get("action") in ("status", "update"):
        from watch.state import control

        if payload["action"] == "update":
            settings(ctx)
        return control(payload["action"])
    if os.getenv("PIXIV_WATCH_JOB") != "1":
        raise PermissionError("仅供收藏追踪定时器调用")
    return bookmarks(ctx, payload)


def scrape(ctx: PluginContext, target, payload):
    # Never allow generic UI/URL imports to select a different visibility or PID.
    pid = os.getenv("PIXIV_WATCH_PID", "")
    if not re.fullmatch(r"[1-9][0-9]{0,11}", pid) or target != "pixiv:" + pid:
        raise PermissionError("请从插件面板配置收藏追踪")
    return artwork(ctx, target, pid)
