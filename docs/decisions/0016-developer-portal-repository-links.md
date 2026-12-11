# ADR 0016 · Developer portal repository links

**Status** Accepted for local implementation on 2026-12-11.

Verified standard accounts create and own publisher profiles through the private registry. In the local developer portal they link a GitHub repository to an app ID in their publisher namespace. The existing operator-maintained app-to-repository mapping authorizes the link. VOID queries the GitHub REST API and stores the canonical repository name and numeric repository ID. Database uniqueness gives each GitHub repository ID and app ID one link. Repeating the same link is idempotent. A changed repository identity or conflicting mapping fails closed. GitHub credentials use the existing server-side read-only token configuration.

The portal uploads a VDK package and full commit SHA to a linked repository in a review workspace. The API uses the existing ZIP limits, manifest validation, artifact admission, GitHub source comparison and marketplace consent flow. The release, artifact and submission commit together. A failed source check rolls back new staging rows. When a repository link exists, the existing VDK submission path and marketplace approval also enforce its pinned repository identity.

The publisher history is scoped to the signed-in publisher and selected workspace. It shows submitted versions and the independent review result and note. Workspace managers continue to use the existing review queue. Approving a release creates a workspace offer, and installation consent remains a separate decision.

The preview uses the loopback marketplace gates and explicit API and web flags. The local test fixture uses separate publisher and reviewer accounts with a simulated GitHub API. OAuth-based repository authorization, unlink or transfer tooling, and hosted package builds remain future platform work. [GitHub repository metadata API](https://docs.github.com/en/rest/repos/repos#get-a-repository)
