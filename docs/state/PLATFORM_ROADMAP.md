# Platform evolution roadmap

The [Core roadmap](IMPLEMENTATION_ROADMAP.md) continues to govern Core product features. This roadmap tracks the extension ecosystem. The [audit](PLATFORM_AUDIT.md) records the baseline and defensive release gates.

## Target architecture

```mermaid
flowchart LR
    Dev["Developer and VDK"] --> Contract["Versioned manifest and platform APIs"]
    Contract --> Registry["Private registry and installation lifecycle"]
    Registry --> DB[("PostgreSQL registry, storage, jobs and outbox")]
    Core["VOID Core and capability checks"] --> Registry
    Core --> Host["Declarative module host"]
    Host --> API["Scoped extension APIs"]
    API --> Core
    API --> DB
    Registry --> Artifacts["Verified declarative artifacts"]
    Artifacts -. later .-> Isolated["Isolated custom UI and runtime"]
    Core -. later .-> AI["Authorized AI tools and knowledge providers"]
```

## Dependencies and acceptance gates

| Order | Directive phases | Work and acceptance |
| --- | --- | --- |
| 1 | 0 | Complete source audit, local baseline, dependency map, threat model and durable handoff. |
| 2 | 1, 2 | Preserve private Core and document repository boundaries. Start manifest validation and stable vocabulary in this monorepo. A sample validates and unsupported fields, scopes, paths, runtimes and contributions fail closed. Hosted changes require authenticated verification. |
| 3 | 3, 5 | Local publisher ownership, immutable manifest versions, workspace offers and first-install consent are implemented. Verified declarative packages and the local update, consent, revocation and rollback lifecycle are implemented. Add independent build provenance, scoped runtime identity and distribution review before external onboarding. |
| 4 | 4, 5 | Add schema-validated JSONB collections keyed by installation. Enforce composite ownership, bounded query operators, cursor pagination, quotas and concurrency. Test mismatched ownership, backup/restore and uninstall retention. |
| 5 | 6, 7, 8 | Local declarative workspace and project views, the VDK and a Canvas reference slice are implemented. Extend the developer workflow with independent distribution and broader contribution contracts. |
| 6 | 6, 8, 14 | Add the reviewed isolated custom UI boundary and a minimal Canvas reference application using the same SDK, storage and consent APIs. Evaluate dependency licensing, permissions and export before expanding to multiplayer. |
| 7 | 7, 10–13, 15 | Add the outbox and private marketplace lifecycle, verified GitHub publishing inputs, isolated builds, artifact digests, human review, developer portal and compatibility/rollback tooling. Verify that the installed release matches the privately approved artifact. |
| 8 | 9, 14, 16, 18 | Authorized app tool discovery and invocation are available. Phase 9 adds versioned app knowledge to VOID Intelligence locally, with provenance, retrieval budgets and revocation. Add broader observability and enforce performance, accessibility and security gates. Sequence other ORBIT apps behind their actual runtime dependencies. |
| 9 | 17, 19 | Prepare founding developer program, governance, entitlements and enterprise controls. Public distribution, paid services and payment activation require owner approval. |

Observability, compatibility tests, migration checks and developer docs accompany each slice. Initial VDK, CLI, SDK and specification can remain in the monorepo. Extract independently when ownership or releases justify it. Core, infrastructure, signing and marketplace backend remain private. Distribute contracts, templates and samples independently once licensing and publishing are approved.

## Repository and release controls

After checking the private organization repository and Vercel integration, add pull request and issue templates, CODEOWNERS for sensitive paths, and a GitHub Actions workflow with read-only default permissions. Run frozen frontend installs, locked Python installs, lint, type checks, tests against a disposable PostgreSQL service, dependency and license checks, and secret scanning. Apply an owner-approved ruleset with required checks and reviews; verify previews and production triggers separately. Use SemVer and changelog entries on independent release boundaries and keep production environments approval-gated.

## Database and security sequence

1. Local Core baseline complete. Revision `0012_core_schema` adopts the runtime schema, and PostgreSQL integration tests cover two-workspace boundaries. Review hosted rollout separately. Keep extending isolation coverage as new Core and extension APIs are introduced.
2. Add publisher/member ownership, application identity, immutable releases/artifact digests, scoped installations, consent and audit rows. Use UUIDv7 for new entities and explicit foreign-key deletion behavior. Resolve updates with transactional compare-and-swap or row locks. Reinstall creates a new credential identity and follows explicit retained-data policy.
3. Installation-owned collection records, bounded schema validation, quotas and pagination are implemented for the private preview. Keep secrets in an encrypted vault boundary. Keep app jobs and transactional outbox entries isolated and revocable.
4. Short-lived storage credentials enforce installation scope, current revision and artifact revocation. Intersect installed scope, caller capability and resource policy for broader user actions. Use short-lived, audience-limited installation credentials for approved background operations. Require current state, grant and version checks on every request.

## Business and developer program

Start with solo technical builders and small teams already using Core. Test independent onboarding with a small private group and measure successful first install, time to build and update, active installations, support effort and per-installation operating cost. Validate whether teams value private apps and marketplace distribution before fixing pricing.

Treat workspace subscriptions, paid apps, runtime usage and publisher commissions as hypotheses. Keep entitlements, billing and metering independent. Verify licenses for published developer packages and ORBIT dependencies, plus brand, privacy and disclosure requirements, before launch. Review India and international payment, tax and payout requirements before provider selection.
