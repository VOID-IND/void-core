# ADR 0013 · Local catalog and hosted whiteboards

**Status** Accepted for local implementation on 2026-12-11.

The development catalog lists verified release offers already authorized for the current workspace. A publisher stages a package through the VDK and existing publisher APIs. A workspace manager independently approves the exact release digests and scopes through the UI. The local catalog requires an explicit web flag and a loopback API. This extends [ADR 0012](0012-declarative-host-and-vdk.md) with whiteboards.

Core derives workspace navigation labels and routes from active hosted contributions. The generic `whiteboard` descriptor uses the manifest's declared collection and a Core-owned renderer. Its allowed elements are rectangles, ellipses, text, lines and arrows. Packages supply data through verified JSON and run no application code. Hosted storage checks human workspace or project capability, approved installation scopes, current availability, the pinned artifact and collection schema. Records share the installation quota and use the existing server-selected workspace or project partition.

A workspace manager can pause or resume a verified installation through an expected-revision change. The transition preserves consent and records, invalidates previously issued credentials and writes a lifecycle event. Uninstallation uses the terminal revocation path. It clears consent and leaves records for retention. Reinstallation and data recovery need a separate lifecycle design.
