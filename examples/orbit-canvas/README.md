# ORBIT Canvas

Canvas is the first reference app for VOID's declarative host. Its package contains one manifest, a Core-rendered board descriptor and a note schema. The board has Ideas, In progress and Decisions lanes. Workspace app pages and individual project boards keep separate notes.

## Local preview

After applying Alembic head to local PostgreSQL, start the API with `PRIVATE_APP_REGISTRY_ENABLED=true` and the web app with `NEXT_PUBLIC_PRIVATE_APP_HOST_ENABLED=true`. Set `NEXT_PUBLIC_API_URL` to the local API base URL including `/api/v1`.

With `VOID_ACCESS_TOKEN` set to a verified local workspace manager's session token, install the example:

```sh
node packages/vdk/bin/void-vdk.mjs install-local examples/orbit-canvas \
  http://127.0.0.1:8000/api/v1 WORKSPACE_ID --approve-manifest-scopes
```

Open **Apps** in the workspace sidebar to use ORBIT Canvas. Open **Canvas** in a project to use that project's board. Use a project you can edit for the write smoke test.

```sh
node examples/orbit-canvas/smoke.mjs \
  http://127.0.0.1:8000/api/v1 WORKSPACE_ID PROJECT_ID INSTALLATION_ID
```

The smoke test creates one workspace note, one project note and one direct VDK storage record, verifies that they stay in their own partitions, moves the project note and cleans up its records and storage credential.
