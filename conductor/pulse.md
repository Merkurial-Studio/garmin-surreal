# Pulse — garmin-surreal

> **Updated:** 2026-12-31 17:05 by checkpoint
> **Captain:** ⚪ Nothing for you
> State only, cap ~60 lines. Rewritten from scratch at every checkpoint —
> if you are appending to this file, you are doing it wrong.

## 📍 Now — what runs where

- **Saturn (production):** `/srv/saturn-docker/garmin/` — `garmin-fetch` (image `garmin-surreal:surreal-v0.1.0`, loop every 300 s, `restart: unless-stopped`, raw + extras on) + `health-surrealdb` (SurrealDB 3.2.4, saturn-net, port 8087). Namespace `health`, db `garmin`, user `garmin_writer`. `.env` 640 claude:docker; tokens in `garminconnect-tokens/` (600, uid 1000); raw FIT files in `fit-files/`. Run `docker compose` there as `claude`.
- **Saturn, Dance-Run:** service `dance-run` (image `garmin-surreal:surreal-v0.2.0`, from main 01ead7f, no git tag) reads `fit-files/` every 300 s and writes `DanceRunSession` and `DanceRunSecond`. `garmin-fetch` stays on v0.1.0.
- **Careful:** a plain `docker compose up -d` may recreate `garmin-fetch` (its config hash differs from the file). Name the service.
- **Backfill:** the `garmin-backfill` container is gone (seen 2026-12-31). The result was never checked.
- **Backups (all Saturn SurrealDBs):** `surrealdb-backup.timer` 03:30 nightly → `/srv/backups/surrealdb/<server>/<date>/` (14 daily + 12 monthly). Script, restore test and README in `/srv/saturn-docker/surrealdb-backup/`. Restore-tested 2026-10-23 for owui, dittodatto and health. Same disk as the data.
- **Repo:** `~/Projects/garmin-surreal`, `main` = tag `surreal-v0.1.0` + conductor commits + the Dance-Run importer (PR #2). Moved to `Merkurial-Studio/garmin-surreal`, the old address still works. 68 tests pass.
- **PlutoII bench:** `pluto-surrealdb` `health/garmin` keeps the bench data. No fetcher runs on PlutoII.

## 🚀 Active tracks

- surrealdb_backend_20261023 → tracks/storage/surrealdb_backend_20261023/plan.md

## ⚠️ Blockers

- None.

## 📋 Next queue

1. Check the one-year backfill: per-table counts on Saturn, spot-check an old day.
2. Watch the Saturn loop for a few days (`docker logs garmin-fetch | grep -E "ERROR|Collision|Skipped"`).
3. Upstream computes the UTC offset once at start: restart `garmin-fetch` after each clock change (next: 2027-03-28).
4. Off-machine copy of `/srv/backups/surrealdb` (backups share Saturn's disk).
5. Dashboard — Arnar starts it in its own session.
6. Read useful raw tables out (sleep sub-scores, SpO2, floors, weather, PRs); later per spec §9: aggregates, MCP/Hermes read tool.

## 📌 Parked

- Upstream bugs left as-is (minimal diff) → plan.md "Known upstream issues".
- Garmin account email change still pending at support (login works with the old address).
