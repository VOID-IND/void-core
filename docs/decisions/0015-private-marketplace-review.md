# ADR 0015 · Private marketplace source review

**Status** Accepted for local implementation on 2026-12-11.

A local operator maps a registry app ID to one independent GitHub repository. A verified publisher who belongs to the destination workspace uses the VDK to register the immutable release and upload its package. The submission explicitly pins the full commit SHA and the verified artifact's SHA-256 digest. VOID reads GitHub repository metadata, the commit, its tree and the required blobs through the fixed GitHub API origin. All package members must match their corresponding regular files byte for byte. The package's `manifest.json` maps to the repository's `void.manifest.json`. Any configured credential stays in the API and needs read-only Contents access.

Each workspace records a separate submission for a release. The publisher can read their own submissions. Workspace managers can review the queue, and a verified manager other than the submitter makes the decision. The review records its actor, time and note. A row lock prevents competing decisions. Approval rechecks publisher eligibility, the app's repository mapping and the exact unrevoked artifact. It writes an offer to the same workspace in the same transaction. The existing installation flow collects consent independently.

When the marketplace preview is enabled, new offers go through review. Prior private offers retain their existing behavior. Rejection is terminal for that workspace and release, so changes are submitted as a new immutable version. Exact retries are idempotent. The preview uses explicit flags and loopback development configuration. The local browser test uses a synthetic GitHub repository and real registry and marketplace services.

Repository mappings are operator-managed. This release verifies retrievable commit content and its relationship to the package. GitHub account onboarding, branch or signature policy, hosted builds, and broader distribution remain platform work. [Git commit API](https://docs.github.com/en/rest/git/commits) · [Git trees API](https://docs.github.com/en/rest/git/trees) · [Git blobs API](https://docs.github.com/en/rest/git/blobs)
