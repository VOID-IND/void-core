# ADR 0025 — Workspace Market and My Apps

**Status** Accepted · 2026-12-12

Market is a dashboard destination with workspace-scoped search and permanent app detail URLs. Workspace members can browse verified workspace offers. Workspace managers control installation, updates, availability, uninstall, and listing withdrawal. Publisher submission and independent review remain the route for new production offers.

My Apps shows current workspace installations and resolves launch destinations from the declarative host. Uninstall remains terminal for its installation identity. A partial unique index permits a new identity with independent storage after revocation. Existing credential, module and citation checks cannot resolve the revoked identity.

Workspace withdrawal removes the listing and prevents new installation or update to that offer. The release, installation data and review history stay intact. The operation requires workspace management and refuses while the release is installed. An offer lock serializes withdrawal with version activation.

Apply `0024_market_offers` before deploying the Market API. Apply `0025_app_reinstallation` after the older API has been replaced. Downgrading the second migration requires that no workspace and app pair has installation history that would violate the former uniqueness constraint.

The production ORBIT Canvas package source lives in the private `VOID-IND/orbit-canvas` repository. The old branded note-board package in Core is now a neutral integration fixture. [ORBIT Canvas](https://github.com/VOID-IND/orbit-canvas)
