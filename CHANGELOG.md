# Changelog

## v1.3.1

- Move Sync now beside Configure in the Pixiv Watch card header so the floating dock no longer covers it at common desktop window sizes.
- Keep progress and the last sync result in the card, including when settings are collapsed.

## v1.3.0

First public release.

- Incremental scans for private and public bookmarks with weekly reconciliation.
- Per-page deduplication and restartable checkpoints shared by scheduled and manual updates.
- Private imports through the NyaGallery CLI, with optional admin controls for the v1.1.0 web bundle.
- Linux installer, systemd templates, upgrade snapshots, rollback and uninstall.
- Offline tests for the sync engine, credential handling and deployment lifecycle.
