# Logging and incident review

Enabled by default for Linux/QMP and native Windows. This records evidence for later debugging without adding a host timer or monitoring service.

| Data | Contents | Retention |
|---|---|---|
| `events` | Startup, server configuration, exception chains/stacks, slow QMP calls, cleanup outcomes, 10-second summaries | Latest 24 hours |
| `actions` | Each action slice: observation/slice ID, requested keys/mouse/wheel, completion/interruption, duration and remaining held inputs | Latest 108,000 entries, by count only |
| `steps` | Full model reply/thought/actions, inference/execution status, screenshot reference, capture/QMP lock/RPC/decode/copy timings | Latest 108,000 entries, by count only |
| `screenshots/` | QMP: exact native PPM capture bytes; Windows: native-resolution JPEG, quality 90 | Latest 3,000 saved images, by count only |

Actions, steps and screenshots **never expire by age**. Variable frequency, pauses and restarts do not remove old entries unless newer entries exceed their count limit. Limits span sessions. Older steps can refer to images already reclaimed by the screenshot ring.

Native QMP images are saved without JPEG recompression. At 1920×1080, 3,000 PPMs occupy about 18.7 GB. The default image limit is count only; an explicit `frame_bytes` recorder override remains available. The DB has a 512 MiB guard; occupancy above approximately 75% reclaims old records in bounded 128-row transactions, replacing the old quarter-table deletion that caused a writer stall. WAL adds transient overhead. Count trimming runs after insertions; periodic maintenance shares the optional writer. Storage pressure can shorten DB history. Freed pages are reused rather than shrinking the DB after each delete.

Routine successful component timings live in steps rather than duplicate runtime messages. The last 256 lifecycle breadcrumbs are held in memory and dumped on failure alongside active QMP command/phase and the last 128 command timings. Lock and reply waits have separate bounds. The existing stale-image refusal remains enabled.

## Storage and export

Docker uses `/logs/flight/recorder.sqlite3` plus `/logs/flight/screenshots/` on the private `lumine-client-logs` named volume, retained across client rebuilds and owned by UID/GID 10001. Native Windows defaults to `execution_data/flight/`; `LUMINE_LOG_ROOT` selects the parent directory. The former host `LUMINE_LOG_DIR` bind is no longer used by default Compose; existing host logs are preserved as historical evidence.

Read/export JSONL while the actual client is stopped, without VM/model access:

```bash
client/scripts/client.sh logs summary
client/scripts/client.sh logs events > /private/path/runtime.jsonl
client/scripts/client.sh logs actions > /private/path/actions.jsonl
client/scripts/client.sh logs steps > /private/path/steps.jsonl
# When the client container exists, copy retained screenshots to a new private directory.
docker cp lumine-client:/logs/flight/screenshots /private/path/incident-screenshots
```

Live exports are best-effort snapshots; export after stopping for consistent incident evidence. The image also supports `python -m lumine2_client.runtime_log --root <flight-directory> --table events`. Correlate records through `session_id`, `observation_index`, `capture_id` and `screenshot_path`. Runtime events use UTC ISO timestamps; steps retain local timestamps with UTC offsets and Unix timestamps.

`docker logs` is recent console output, bounded by Docker's local driver to 2×5 MiB. `--execution-data-path` enables an **additional append-only legacy JSONL export outside automatic retention**; omit it for continuous operation. Export steps when existing analyzers need JSONL. `--record-frames` additionally embeds processed base64 frames and defaults off; native screenshot recording does not depend on it.

## Failure and performance limits

One optional background worker writes images/DB records and performs bounded maintenance. Up to eight images and 2,048 other records queue. **Overflow silently drops incoming evidence; IO/init failure silently disables the affected recorder/export. Neither stops the client or releases input solely because of logging.** A stalled writer cannot grow an unlimited backlog. Drop counts are available in memory and successful runtime summaries. No emergency stdout/stderr dumps are emitted. Missing screenshot paths are null; queued writes can still be lost on failure. An unwritable optional JSONL export and malformed diagnostic history do not block valid actions. Real model/action/capture/freshness protections remain active.

Screenshots, model replies and actions contain user content and stay private; never commit them or send them automatically. Diagnostic events omit authentication, environment variables, QMP arguments/results and HTTP bodies; stack traces omit local variables. Model-input JPEG preprocessing is unchanged; native QMP evidence is PPM, not video or independent GPU output. SIGKILL/power loss or optional-recorder failure can leave gaps. Inspect the game and close login/password dialogs before starting automatic control. Planner evidence has the same best-effort policy, documented in [PLANNER.md](PLANNER.md).
