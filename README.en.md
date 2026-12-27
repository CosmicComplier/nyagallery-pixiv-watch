# NyaGallery Pixiv Watch

[中文文档](README.md) · [Releases](https://github.com/CosmicComplier/nyagallery-pixiv-watch/releases)

Archive your own private Pixiv illustration bookmarks or follow public bookmarks by UID. New files use private visibility. Existing archives survive unbookmarking. The default daily check reads two 48-item pages per collection, extending the scan until it overlaps the previous first page. A full scan runs every seven days.

## Install

Target environment: Linux with systemd, Python 3.11+, FFmpeg and the official [NyaGallery v1.1.0 release](https://github.com/NayaCcR/NyaGallery/releases/tag/v1.1.0) with SQLite and local originals. The working directory must contain `config.yaml`, `storage/nyagallery-v2.db`, `sdk/python` and `plugins/pixiv-scraper/main.py`. Configure the Python runtime in NyaGallery. Use the gallery service account with sudo access for system units.

Extract the release and run these commands from its root. Substitute your gallery working directory. Use `--binary` to select a specific gallery executable.

```sh
python3 deploy/manage.py check --root /srv/nyagallery
python3 deploy/manage.py install --root /srv/nyagallery
```

For the optional Sync now button, append `--panel http://127.0.0.1:8081` using your trusted gallery URL. The adapter verifies the supported release bundle before creating an external frontend under `web/out`. Move this override aside before upgrading NyaGallery. Custom frontends require explicit replacement with `--replace-panel`.

Rescan plugins in Admin → Plugins and refresh. Enter your own PHPSESSID for signed-in modes, save, then enable the plugin. Private modes infer your UID. To follow public bookmarks, enter comma-separated UIDs. Anonymous access may return 400 or 401. Configure the server-side HTTP proxy only if needed. Use trusted connections and keep credentials and runtime files private.

The timer checks for due work every five minutes. Set recent pages to zero for full scans. Manual updates resume unfinished work and preserve a future scheduled check. Inspect `journalctl -u pixiv-watch.service` for progress. The web API and upstream Python internals can change. Respect platform rules and creators' rights when archiving content.

## Upgrade and removal

The optional Sync now button appears beside Configure in the Pixiv Watch header. The card shows progress and the latest result even with settings collapsed.

Run the install command from the new release, including the panel option if used. Save the printed snapshot name. Rollback restores the previous installation files while keeping current sync progress. Disable the plugin before removal. Rescan plugins and reload after changes.

```sh
python3 deploy/manage.py rollback --root /srv/nyagallery --backup snapshot-NAME
python3 deploy/manage.py uninstall --root /srv/nyagallery
```

Use `--files-only` to manage units yourself. Rendered units are available under the installation snapshot. Keep the same option for rollback.

[MIT](LICENSE) · [Third-party notices](THIRD_PARTY.md)
