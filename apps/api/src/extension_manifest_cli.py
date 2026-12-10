"""Validate a local extension manifest or emit its developer-facing JSON Schema."""

import argparse
import json
from pathlib import Path
import sys

from pydantic import ValidationError

from src.schemas.extension_manifest import (
    MAX_MANIFEST_BYTES,
    extension_manifest_json_schema,
    parse_extension_manifest,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="validate a local manifest file")
    validate.add_argument("manifest", type=Path)
    validate.add_argument("--platform-api-version", required=True)
    commands.add_parser("schema", help="write the version 1 JSON Schema to stdout")
    args = parser.parse_args()

    if args.command == "schema":
        print(json.dumps(extension_manifest_json_schema(), indent=2))
        return 0

    try:
        with args.manifest.open("rb") as source:
            manifest = parse_extension_manifest(
                source.read(MAX_MANIFEST_BYTES + 1),
                platform_api_version=args.platform_api_version,
            )
    except ValidationError as exc:
        print(exc.json(include_input=False, include_context=False, include_url=False), file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(f"Valid manifest for {manifest.id} {manifest.version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
