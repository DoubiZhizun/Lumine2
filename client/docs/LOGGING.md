# Logging and incident review

Enabled by default for Linux/QMP and native Windows. This records evidence for later debugging without adding a host timer or monitoring service.

| Data | Contents | Retention |
|---|---|---|
| `events` | Startup, server configuration, exception chains/stacks, slow QMP calls, cleanup outcomes, 10-second summaries | Latest 24 hours |
| `actions` | Each action slice: observation/slice ID, requested keys/mouse/wheel, completion/interruption, duration and remaining held inputs | Latest 108,000 entries, by count only |
| `steps` | Full model reply/thought/actions, inference/execution status, screenshot reference, capture/QMP lock/RPC/decode/copy timings | Latest 108,000 entries, by count only |
| `screenshots/` | Each successful observation as a native-resolution JPEG, quality 90 | Latest 3,000 images, by count only |

Actions, steps and screenshots **never expire by age**. Variable frequency, pauses and restarts do not remove old entries unless newer entries exceed their count limit. Limits span sessions. Older steps can refer to images already reclaimed by the screenshot ring.

Additional disk guards cap images at 4 GiB and the database at 512 MiB. Database occupancy above approximately 75% triggers early reclamation; storage pressure can shorten retained counts and produces `storage_budget_pruned`. WAL and in-progress writes add a small transient overhead. Count trimming runs after every insertion; runtime expiry and space checks run approximately every five seconds in the same writer. Shutdown does a final sweep; no cleanup process runs while stopped, and startup expires old runtime events. Freed database pages are reused, so its file need not shrink immediately.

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

`docker logs` is recent console output, bounded by Docker's local driver to 2×5 MiB. `--execution-data-path` enables an **additional append-only legacy JSONL export outside automatic retention**; omit it for continuous operation. Export steps when existing analyzers need JSONL. `--record-frames` additionally embeds processed base64 frames and defaults off; default JPEG retention does not depend on it.

## Failure and performance limits

One background worker encodes images, writes the database and prunes history. At most eight raw images and 2,048 other records can queue. Storage failure or overflow explicitly stops evaluation and attempts input release rather than silently losing evidence. Cleanup phases are independent and preserve the original exception. Screenshots enqueue before HTTP inference, so observations whose model request fails still have an image.

Screenshots, model replies and actions contain user content and stay private; never commit them or send them automatically. Diagnostic events omit authentication, environment variables, QMP arguments/results and HTTP bodies; stack traces omit local variables. JPEG is lossy, not video or independent passed-through GPU recording. SIGKILL/power loss can lose the pending queue tail; neither guaranteed key-up nor power-loss durability is claimed. Inspect the game and close login/password dialogs before starting automatic control.
