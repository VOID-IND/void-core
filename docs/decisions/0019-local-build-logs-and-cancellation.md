# ADR 0019 — Local Build Logs and Cancellation

- Status: Accepted
- Date: 2026-12-12

The local build worker records up to five ordered, timestamped log entries per attempt in PostgreSQL. Entries report the claim, pinned source retrieval, isolated VDK packaging, artifact verification and the outcome. Errors use the same bounded diagnostics as the build status. Repository content, credentials and raw subprocess output stay out of the log. Existing attempts retain their status and may have no historical log entries.

Log reads and cancellation require publisher ownership and access to the target workspace. A cancellation names the target attempt. A queued cancellation records an outcome for the next attempt without claiming work. A running cancellation ends the current attempt and clears its lease. Both persist the cancelled status and log in one transaction. Replaying the cancellation for the same cancelled attempt returns the same outcome. A cancelled build can be retried explicitly as a new attempt.

Cancellation and publication lock the same job row. If cancellation wins, the worker cannot admit the artifact or create a marketplace submission. If publication commits first, cancellation returns a conflict. Workers check the active attempt during GitHub retrieval and VDK packaging, cancel the underlying task, and reap a running VDK process. Existing lease recovery also logs the expired attempt before claiming the next one.
