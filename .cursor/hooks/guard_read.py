#!/usr/bin/env python3
"""Cursor beforeReadFile hook: stop the agent from reading secret files into its context.

Blocks .env files (except example/sample/template), private keys, and common credential files.
Exit 0 always; the JSON on stdout carries the allow/deny decision.
"""
import json
import os
import re
import sys

ALLOWED_ENV = {".env.example", ".env.sample", ".env.template"}
SECRET_PATTERNS = [
    r"^\.env(\..+)?$",                              # .env, .env.local, .env.prod
    r"\.(pem|key|p12|pfx|keystore|jks)$",           # key material
    r"^id_(rsa|dsa|ecdsa|ed25519)$",                # ssh keys
    r"^(credentials|secrets?)\.(json|ya?ml|toml)$", # credential files
    r"^\.netrc$|^\.pypirc$|^\.npmrc$",
]


def decide(path: str) -> dict:
    name = os.path.basename(path or "")
    if name in ALLOWED_ENV:
        return {"permission": "allow"}
    if any(re.search(p, name, re.IGNORECASE) for p in SECRET_PATTERNS):
        return {
            "permission": "deny",
            "user_message": (
                f"Blocked agent read of secret file: {name}. "
                "Use .env.example for variable names."
            ),
        }
    return {"permission": "allow"}


if __name__ == "__main__":
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        data = {}
    print(json.dumps(decide(data.get("file_path", ""))))
