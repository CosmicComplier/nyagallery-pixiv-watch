"""All access to v1.1.0 implementation details stays in this module."""

import importlib.util
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler

from .errors import WatchError, classify


class PixivOnly(HTTPRedirectHandler):
    handler_order = 100

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirect = urlsplit(newurl)
        if redirect.scheme != "https" or redirect.netloc != "www.pixiv.net":
            raise PermissionError("拒绝向站外转发登录信息")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def protect_session(ctx):
    opener = getattr(ctx.http, "_opener", None)
    if opener is None:
        raise WatchError("incompatible")
    opener.add_handler(PixivOnly())


def fetch_artwork(ctx, target):
    path = Path(__file__).resolve().parents[4] / "plugins/pixiv-scraper/main.py"
    if not path.is_file():
        raise WatchError("incompatible")
    spec = importlib.util.spec_from_file_location("official_pixiv", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, "_fetch_artwork", None)):
        raise WatchError("incompatible")
    try:
        return module._fetch_artwork(ctx, target)
    except Exception as exc:
        raise WatchError(classify(exc, "artwork")) from None
