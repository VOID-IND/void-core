# VOID application manifest v1

This private workspace package exposes the [JSON Schema](manifest-v1.schema.json) and [TypeScript declarations](index.d.ts) for the initial declarative manifest. Use the schema in your editor. The server validator also checks semantic rules and the selected host version.

From the Core checkout, validate the sample with:

```sh
PYTHONPATH=apps/api apps/api/.venv/bin/python -m src.extension_manifest_cli validate \
  packages/app-specification/examples/notes.manifest.json --platform-api-version 1.0.0
```

Use the API version that the target host advertises when the host becomes available. `1.0.0` is the example's test host. The package and command currently validate manifest metadata. Publisher ownership, artifact existence, installation consent, and runtime APIs are part of later increments.

See [extension architecture](../../docs/architecture/EXTENSION_ARCHITECTURE.md) for the contract, validation rules and compatibility policy.
