# ADR 0017 — Local GitHub VDK Builds

- Status: Accepted
- Date: 2026-12-12

The developer portal can build a release from a linked repository at a full Git commit SHA. The API checks publisher ownership, workspace access, the operator-approved repository, and the numeric GitHub ID pinned by the link. It fetches the root manifest, then the regular files declared as UI entries or collection schemas from the completed commit tree. Git blob hashes and input limits are checked as the files are read.

A fresh private directory stages the source alongside the local, trusted VDK and its installed ZIP dependency. The child process receives a cleared environment with a fixed timezone, filesystem permissions scoped to that directory and the output file, a Node heap limit and a wall-clock deadline. The builder runs the VDK packaging command. Repository scripts, dependency installation and arbitrary build commands are outside this contract. The build output is checked against the staged source byte for byte before artifact admission.

Successful builds atomically enter the existing workspace review flow. Migration `0020_github_build_provenance` adds the Git tree SHA and runner version to the existing repository, commit and artifact SHA-256 evidence on the review record. Identical retries return the original submission. Manual submissions retain their original provenance. Approval still requires an independent workspace manager and the exact digest. Installation requires separate workspace consent.

The build is synchronous and available only through the local developer portal preview. A hosted runner, job queue, and support for executing repository code require a separate architecture decision.
