"""Export the implemented API only, and validate the generated OpenAPI 3.1 contract."""
import argparse
import json
from pathlib import Path
import runpy
import sys
from urllib.request import urlopen

import yaml
from openapi_spec_validator import validate


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def build_schema(settings=None):
    create_app = runpy.run_path(str(ROOT / "cmd/app/main.py"))["create_app"]
    return create_app(settings).openapi()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", help="Optional running API URL, e.g. http://127.0.0.1:8000")
    args = parser.parse_args()
    if args.url:
        with urlopen(args.url.rstrip("/") + "/openapi.json", timeout=15) as response:
            schema = json.load(response)
    else:
        schema = build_schema()
    validate(schema)
    target = ROOT / "openapi.yaml"
    target.write_text(yaml.safe_dump(schema, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print("openapi.yaml: exported and validated")


if __name__ == "__main__":
    main()
