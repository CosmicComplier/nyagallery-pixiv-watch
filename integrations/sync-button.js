// Receives the gallery's own React, Button, API client and query cache.
function usePixivWatch({ React, Button, request, cache, selected, enabled, dirty, t }) {
  const h = React.createElement;
  const [status, setStatus] = React.useState(null);
  const [error, setError] = React.useState("");
  const [sending, setSending] = React.useState(false);
  const ticket = React.useRef(0);
  const active = ["pending", "running", "listing", "importing"].includes(status?.phase);

  async function load(action) {
    const id = ++ticket.current;
    try {
      const reply = await request("/api/v1/plugin-services/service:pixiv-watch", {
        method: "POST",
        body: JSON.stringify({ action })
      });
      if (ticket.current !== id) return;
      const result = reply.result;
      setError("");
      setStatus(result);
      if (active && result.phase === "idle") {
        cache.invalidateQueries({ queryKey: ["plugins", "logs"] });
        cache.invalidateQueries({ queryKey: ["assets"] });
      }
    } catch (err) {
      if (ticket.current === id) setError(err.message || t("无法读取同步状态", "Status unavailable"));
    } finally {
      if (action === "update") setSending(false);
    }
  }

  React.useEffect(() => {
    if (selected && enabled) load("status");
    else setStatus(null);
    return () => { ticket.current++; };
  }, [selected, enabled]);

  React.useEffect(() => {
    if (!selected || !enabled || sending || !active) return;
    const timer = setInterval(() => load("status"), error ? 10000 : 4000);
    return () => clearInterval(timer);
  }, [selected, enabled, sending, active, status, error]);

  if (!selected) return null;

  function describe() {
    if (!enabled) return t("启用后可同步", "Enable to sync");
    if (error) return error;
    if (sending || status?.phase === "pending") return t("正在启动…", "Starting…");
    if (status?.phase === "listing") return t("已读取 ", "Read ") + status.remaining + t(" 件收藏", " bookmarks");
    if (status?.phase === "importing") return status.remaining
      ? t("待检查 ", "Remaining ") + status.remaining + t(" 件", "")
      : t("正在生成预览图…", "Generating previews…");
    if (active) return t("正在同步…", "Syncing…");
    if (dirty) return t("请先保存配置", "Save changes first");
    if (status?.phase === "retry") {
      const messages = {
        login: t("请更新登录凭据", "Refresh your session"),
        anonymous: t("匿名访问受限，请检查公开模式", "Anonymous access restricted"),
        rate_limit: t("Pixiv 请求受限", "Pixiv rate limit"),
        network: t("请检查网络和代理", "Check network and proxy"),
        disk: t("磁盘空间不足", "Disk full"),
        response: t("收藏接口响应异常", "Unexpected bookmarks response"),
        incompatible: t("请检查 SDK 和官方插件版本", "Check SDK and scraper versions"),
        denied: t("访问被拒绝", "Access denied"),
        rejected: t("请检查账号和访问权限", "Check account and permissions")
      };
      const next = new Date(status.next * 1000).toLocaleTimeString();
      return (messages[status.error] || t("同步失败", "Sync failed")) + t("，重试时间 ", " · Retry at ") + next;
    }
    if (status?.phase === "paused") return t("待继续检查 ", "Pending ") + status.remaining + t(" 件", "");
    if (!status?.finished) return "";
    const date = new Date(status.finished * 1000).toLocaleString(undefined, {
      month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit"
    });
    const mode = status.mode === "recent" ? t("增量", "Recent") : t("全量", "Full");
    const coverage = status.pages_read ? mode + " " + status.pages_read + t(" 页", " pages") : mode;
    return [date, coverage, t("新增 ", "Added ") + status.imported, t("跳过 ", "Skipped ") + status.skipped,
      t("不可用 ", "Unavailable ") + status.masked, t("失败 ", "Failed ") + status.failed].join(" · ");
  }

  return {
    button: h(Button, { type: "button", size: "sm", disabled: !enabled || dirty || sending || active,
      style: { scrollMarginBlock: "7rem" },
      onClick: () => { setSending(true); setError(""); load("update"); } },
      active || sending ? t("同步中…", "Syncing…") : t("立即同步", "Sync now")),
    summary: h("div", { role: "status", "aria-live": "polite",
      className: error || status?.failed ? "text-xs text-destructive" : "text-xs text-muted-foreground" },
      describe())
  };
}
