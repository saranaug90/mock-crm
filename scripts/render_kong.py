"""Write kong/kong.yml from kong/kong.template.yml, filling in the consumer keys from .env."""

import os
from pathlib import Path

from dotenv import load_dotenv

TEMPLATE = Path("kong/kong.template.yml")
OUTPUT = Path("kong/kong.yml")
KEYS = ["CRM_READ_KEY", "CRM_WRITE_KEY", "ANTHROPIC_API_KEY"]


def main() -> None:
    load_dotenv()
    text = TEMPLATE.read_text(encoding="utf-8")
    for name in KEYS:
        value = os.environ.get(name)
        if not value:
            raise SystemExit(
                f"{name} is not set in .env: refusing to write a gateway config without it"
            )
        text = text.replace("${" + name + "}", value)
    OUTPUT.write_text(text, encoding="utf-8")
    print(f"Wrote {OUTPUT} with {len(KEYS)} keys")


if __name__ == "__main__":
    main()
