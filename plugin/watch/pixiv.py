"""Validate source selection and normalize bookmark pages and media."""

import os
import re
from urllib.parse import urlencode, urlsplit

from .compat import fetch_artwork, protect_session
from .errors import WatchError, classify

COOKIE_PREFIX = "PHPSESSID" + "="


def settings(ctx):
    cfg = ctx.config
    scope = cfg.get("scope", "public")
    uids = list(dict.fromkeys(filter(None, re.split(r"[,，\s]+", str(cfg.get("uid") or "")))))
    hours = str(cfg.get("interval_hours", 24))
    if not re.fullmatch(r"0|[1-9][0-9]{0,3}", str(cfg.get("recent_pages", 2))):
        raise ValueError("日常检查页数须为 0 到 9999 之间的整数")
    if not re.fullmatch(r"[1-9][0-9]{0,4}", hours):
        raise ValueError("检查间隔须为正整数小时")
    if any(not re.fullmatch(r"[1-9][0-9]{0,11}", u) for u in uids):
        raise ValueError("UID 须为数字，多个账号用逗号分隔")
    if scope == "public":
        cfg.pop("phpsessid", None)
        if not uids:
            raise ValueError("公开模式请填写 UID")
        sources = [(u, "show") for u in uids]
    elif scope in ("public_login", "private", "both"):
        value = str(cfg.get("phpsessid") or "").strip().removeprefix(COOKIE_PREFIX).rstrip(";")
        match = re.fullmatch(r"([1-9][0-9]{0,11})_[a-zA-Z0-9%._~=-]+", value)
        if not match or (scope != "public_login" and uids and uids != [match[1]]):
            raise ValueError("请检查 PHPSESSID 与本人 UID 是否匹配")
        cfg["phpsessid"] = value
        protect_session(ctx)
        sources = [(match[1], "hide")]
        if scope == "public_login":
            sources = [(uid, "show") for uid in (uids or [match[1]])]
        if scope == "both":
            sources.append((match[1], "show"))
    else:
        raise ValueError("收藏范围无效")
    return int(hours), sources


def bookmarks(ctx, payload):
    hours, sources = settings(ctx)
    index, offset = int(payload["index"]), int(payload["offset"])
    uid, rest = sources[index]
    params = urlencode(dict(tag="", offset=offset, limit=48, rest=rest, lang="zh"))
    url = f"https://www.pixiv.net/ajax/user/{uid}/illusts/bookmarks?{params}"
    headers = {"Referer": f"https://www.pixiv.net/users/{uid}/bookmarks/artworks"}
    if ctx.config.get("phpsessid"):
        headers["Cookie"] = COOKIE_PREFIX + ctx.config["phpsessid"]
    try:
        data = ctx.http.get_json(url, headers=headers)
    except Exception as exc:
        default = "anonymous" if ctx.config.get("scope") == "public" else "network"
        raise WatchError(classify(exc, default)) from None
    try:
        if data.get("error"):
            raise WatchError("rejected")
        body = data["body"]
        total, works = int(body["total"]), body["works"]
        if total < 0 or not isinstance(works, list) or (not works and offset < total):
            raise ValueError()
        items = {}
        masked = 0
        for w in works:
            pid = str(w.get("id", ""))
            if (
                w.get("isMasked")
                or w.get("title") == "-----"
                or not re.fullmatch(r"[1-9][0-9]{0,11}", pid)
            ):
                masked += 1
                continue
            items[pid] = (
                1 if str(w.get("illustType")) == "2" else max(1, int(w.get("pageCount") or 1))
            )
        return dict(
            hours=hours,
            sources=len(sources),
            items=items,
            masked=masked,
            recent_pages=int(ctx.config.get("recent_pages", 2)),
            count=len(works),
            total=total,
        )
    except (ValueError, KeyError, TypeError, AttributeError):
        raise WatchError("response") from None


def artwork(ctx, target, pid):
    settings(ctx)
    art = fetch_artwork(ctx, target)
    if str(art.source_id) != pid or not art.media:
        raise ValueError("作品编号或原图列表无效")
    if art.age_rating in ("r18", "r18g"):
        label = {"r18": "R-18", "r18g": "R-18G"}[art.age_rating]
        if label not in art.source_tags:
            art.source_tags.append(label)
        canonical = "rating:" + art.age_rating
        if canonical not in art.canonical_tags:
            art.canonical_tags.append(canonical)
    skip = set(os.environ.get("PIXIV_WATCH_SKIP", "").split(","))
    art.media = [m for m in art.media if str(m.page_index or 0) not in skip]
    for m in art.media:
        u = urlsplit(m.url)
        if u.scheme != "https" or not (u.hostname or "").endswith(".pximg.net"):
            raise ValueError("原图来源异常")
    return {"artworks": [art] if art.media else []}
