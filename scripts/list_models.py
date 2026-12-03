"""List available tool-capable Gemini or OpenRouter model IDs."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Running a script puts its own folder on sys.path, so add the project root.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from runtime.providers import PROVIDERS, list_free_models, list_models  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=tuple(PROVIDERS))
    parser.add_argument(
        "--free",
        action="store_true",
        help="list only models marked free by the selected provider",
    )
    args = parser.parse_args()

    models = (
        list_free_models(args.provider)
        if args.free
        else list_models(args.provider)
    )
    if models and models[0].startswith("Error:"):
        print(models[0], file=sys.stderr)
        return 1
    for model in models:
        print(model)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
