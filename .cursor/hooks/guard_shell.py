#!/usr/bin/env python3
"""Cursor beforeShellExecution hook: block commands that would print secrets, ask on risky git.

deny: printing .env/key files, dumping the environment, echoing secret-looking variables.
ask:  force pushes, pushing to main, deleting branches/history.
"""
import json
import re
import sys

DENY = [
    (r"\b(cat|less|more|head|tail|bat|nl|strings|xxd|open|grep|rg|awk|sed|cut|sort|diff|cp|scp|curl)\b[^|;&]*(^|[\s/])\.env(?!\.(example|sample|template))(\.[\w.-]+)?\b",
     "prints a .env file"),
    (r"\b(cat|less|more|head|tail|bat)\b[^|;&]*\.(pem|key|p12|pfx)\b", "prints a key file"),
    (r"(^|[;&|]\s*)(printenv|env|set|export\s+-p)\s*($|[;&|])", "dumps the environment"),
    (r"(^|[;&|]\s*)printenv\b", "prints environment variables"),
    (
        r"\becho\b[^|;&]*\$\{?\w*(KEY|TOKEN|SECRET|PASSWORD|PASS|PWD)\w*",
        "echoes a secret-looking variable",
    ),
]
ASK = [
    (r"\bgit\s+push\b.*(\s--force\b|\s-f\b|\s--force-with-lease\b)", "force push"),
    (r"\bgit\s+push\b[^;&|]*\s(\S+:)?(main|master)(\s|$)", "push to main"),
    (
        r"\bgit\s+(reset\s+--hard|clean\s+-[a-z]*f|branch\s+-D|filter-branch|filter-repo)\b",
        "destructive git command",
    ),
]


def decide(cmd: str) -> dict:
    for pattern, why in DENY:
        if re.search(pattern, cmd, re.IGNORECASE):
            return {
                "permission": "deny",
                "user_message": f"Blocked: command {why}.",
                "agent_message": (
                    f"This command was blocked because it {why}. "
                    "Never print secret values; refer to variables by name "
                    "and read .env.example for names."
                ),
            }
    for pattern, why in ASK:
        if re.search(pattern, cmd, re.IGNORECASE):
            return {"permission": "ask", "user_message": f"Confirm {why}: {cmd}"}
    return {"permission": "allow"}


if __name__ == "__main__":
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        data = {}
    print(json.dumps(decide(data.get("command", ""))))
