"""Demo authorization server: print a signed CRM token.

Usage: uv run python scripts/issue_token.py <user> <scope>
"""

import os
import sys

from dotenv import load_dotenv

from mock_crm.crm_tokens import issue_token

load_dotenv()
secret = os.environ.get("CRM_TOKEN_SECRET")
if not secret:
    raise SystemExit("Missing CRM_TOKEN_SECRET in .env")

user, scope = sys.argv[1], sys.argv[2]
print(issue_token(user, scope, secret))
