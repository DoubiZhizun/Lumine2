# Server changes

## 2026-12-06 — existing-container deployment verified

- Updated the existing server container in place from implementation commit
  `ed0885c`, preserving a backup of the previous server source. The operator
  restarted the container; no production image rebuild or host changes.
- Actual Python 3.13 container environment: 59 selected CPU regressions pass.
  A seven-request GPU smoke returned valid actions and retained both supplied
  thoughts across instruction changes; episode turns remained continuous.
  This smoke sent no game inputs.
- The client now negotiates the capability, keeps one stable follow-instructions
  system prompt, injects plans sparsely and validates acknowledgements. Initial
  live checks retained earlier episodes and recorded zero system-change resets;
  navigation efficacy and long-run stability remain separate validation work.
- The complete CUDA runtime image has not been rebuilt; the Docker packaging
  and lightweight protocol test target remain ready for a later image update.

## 2026-12-06 — external planner thought prefix

- Added optional `external_thought_v1` (`id`, `text`) to HTTP/SSE current-frame
  requests. With a fixed system, the supplied thought is prefilled before the
  generated action; native SASH promotes the actual completed turn and retains
  older reasoning episodes. Original requests remain unchanged.
- Added health capability, response acknowledgement and request-log provenance.
  No mode switch, synthetic historical actions, weight update or new watchdog.
- Updated Docker packaging: a pinned CPU-only `protocol-test` target, an optional
  broader `test` target and installed-module verification. Tests are absent from
  the final runtime. CPU target passes 19 tests; GPU inference and full CUDA
  runtime build await the existing server's SSH access/deployment.
- Main worktree only; production server/client have not been updated. Rollback:
  clients omit the field to retain the old API behavior, or restore the previous
  server files/image after stopping the corresponding client. Preserve model
  weights, caches, planner state and logs during any deployment.

## 2026-12-06 — generation policy independent of SASH history

Add per-request allow_self_thinking=false with self_thinking_control_v1 capability negotiation. Force action decoding while accepting existing reasoning episodes and external_thought prefixes. Preserve legacy action_only history restrictions and default Adaptive behavior. JSON/SSE expose zero-generated-reasoning decoder receipts. Docker packaging checks the parser;CPU protocol22 tests and actual-container44 selected tests pass. Client external mode maps to this field and verifies receipts. Existing container files are backed up and installed;PID1 still needs the operator's container restart before GPU/live acceptance. Full CUDA production image rebuild is left to the operator.

Activation follow-up: operator restarted the existing container;capability negotiation and36 zero-input GPU requests passed with18 external thought prefixes,zero generated reasoning,15 retained episodes and continuous36-turn state. The first smoke used an incomplete system prompt and hit existing format retries;the production prompt fixed it. Client restored22:37:11,458 live zero-reasoning decoder receipts/8 single-use hints and about4.96Hz. Existing Windows/remote host unchanged;production CUDA image rebuild remains untested. Backups and exact evidence are private and routed by the host runbook.
