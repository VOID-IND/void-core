# ADR 0014 · Local sandbox worker UI

**Status** Accepted for local implementation on 2026-12-11.

The local workspace host accepts a `sandbox-worker` descriptor in a verified artifact. It binds one workspace contribution to one manifest-declared collection. The optional preview requires the API and web sandbox flags. The API also requires a development environment and a loopback frontend origin. The web requires a loopback API.

Core mounts a trusted renderer in an opaque-origin iframe with `sandbox="allow-scripts"`. A worker created inside the frame executes the verified classic JavaScript source. The worker requests bounded native controls and receives input events. The frame renders strings as text using browser DOM methods. It has a restrictive CSP, including `default-src 'none'`, `connect-src 'none'` and `frame-src 'none'`. A nonce authorizes Core's frame script and styles. Blob workers inherit the frame's policy. The channel is a `MessagePort` transferred to the specific iframe window and initialized only by its parent.

The parent binds storage operations to the mounted workspace, installation, contribution and revision. The worker protocol accepts record operations and data. The browser's human access token stays in Core. The API rechecks CapBAC, active installation, consented scopes, pinned artifact, matching revision and declared collection on source and storage requests. Hosted worker records share the installation quota and use a server-selected `ui:<module-id>` partition. A status check detaches and aborts an expired or revoked frame. The API enforces revocation immediately, independently of the polling interval.

This preview supports text, text inputs, buttons and classic worker JavaScript. It targets local development. Hosted third-party distribution needs browser compatibility review, resource isolation and operational controls. The worker and browser share device resources, so scripts are not protected by a separate OS resource limit. Browser CSP behavior used here follows [CSP Level 3](https://www.w3.org/TR/CSP/).
