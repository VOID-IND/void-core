# ADR 0020 — Hosted Extension Platform

- Status: Accepted

Keep the existing Vercel frontend and FastAPI projects. Hosted extension surfaces require an explicit backend opt-in and an exact HTTPS frontend origin. Browser enablement also requires the approved HTTPS API origin. The registry, workspace authorization, immutable artifact and independent review rules apply in both environments.

Run the existing PostgreSQL build queue consumer as a Vercel Daemon with its own deployment project. The image contains Python, Node and the trusted VDK. It receives the database URL and repository allowlist as runtime configuration. The service accepts no public build requests and executes only the existing VDK packaging operation. Vercel FastAPI requests can enqueue builds once the operator enables the hosted worker gate. They start no queue consumer. The embedded loopback worker consumes local jobs, and the daemon consumes hosted jobs, including when they share a database.

Publish the worker and verify its startup before enabling hosted build submissions. Keep repository credentials read-only and scoped to the publisher repositories in the operator mapping. Continue recording source commit, verified artifact digest and each attempt's logs on the existing database.
