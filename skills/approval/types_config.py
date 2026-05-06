#!/usr/bin/env python3
# Vendored from agentmail-to/agentmail-approval-inbox (MIT).
# Original: python/types_config.py
# https://github.com/agentmail-to/agentmail-approval-inbox/blob/main/python/types_config.py
#
# This file is the upstream loader, verbatim, plus an argparse CLI at
# the bottom so the Valet agent can shell out to it from the SOUL
# workflow:
#
#   python3 skills/approval/types_config.py list --yaml types.yaml
#     -> JSON list of all configured types
#
#   python3 skills/approval/types_config.py render --yaml types.yaml
#     -> the prompt-fragment text the agent inlines into Claude prompts
#
# Requires PyYAML (pip install pyyaml). The Valet runtime ships with
# pyyaml available; if you're running locally, `pip install pyyaml`.
"""
Loads approval_types.yaml and exposes the type list to the classifier prompt
and the action runner. Re-loads on every call so live edits to the YAML take
effect without restarting the agent.
"""

from dataclasses import dataclass
from pathlib import Path

import yaml

CONFIG_FILE = Path("approval_types.yaml")


@dataclass
class TypeConfig:
    type: str
    description: str
    classifier_hints: dict  # {senders: [], keywords: []}
    extract_fields: list[str]
    approve: dict  # {forward_to?, webhook?, reply_to_sender?}
    decline: dict


def load(path: Path | None = None) -> list[TypeConfig]:
    cfg_path = path if path is not None else CONFIG_FILE
    if not cfg_path.exists():
        return []
    try:
        data = yaml.safe_load(cfg_path.read_text())
    except Exception as e:
        print(f"  ! approval_types.yaml malformed: {e}")
        return []
    out: list[TypeConfig] = []
    for entry in (data or {}).get("types", []) or []:
        out.append(TypeConfig(
            type=entry["type"],
            description=entry.get("description", ""),
            classifier_hints=entry.get("classifier_hints", {}) or {},
            extract_fields=entry.get("extract_fields", []) or [],
            approve=entry.get("approve", {}) or {},
            decline=entry.get("decline", {}) or {},
        ))
    return out


def find(types: list[TypeConfig], type_name: str) -> TypeConfig | None:
    for t in types:
        if t.type == type_name:
            return t
    return None


def render_for_prompt(types: list[TypeConfig]) -> str:
    """Render the configured types as a readable block for Claude's classifier prompt."""
    if not types:
        return "(no request types configured — every email will be discarded)"
    lines = []
    for t in types:
        senders = ", ".join(t.classifier_hints.get("senders", []) or []) or "(no sender hints)"
        keywords = ", ".join(t.classifier_hints.get("keywords", []) or []) or "(no keyword hints)"
        fields = ", ".join(t.extract_fields) or "(no fields)"
        lines.append(
            f"## {t.type}\n"
            f"  - description: {t.description}\n"
            f"  - sender hints: {senders}\n"
            f"  - keyword hints: {keywords}\n"
            f"  - fields to extract: [{fields}]"
        )
    return "\n\n".join(lines)


# ---------------------------------------------------------------------------
# CLI shim — added by the Valet port.
# Two subcommands: `list` (JSON) and `render` (prompt-fragment text).
# ---------------------------------------------------------------------------

def _types_to_jsonable(types: list[TypeConfig]) -> list[dict]:
    return [
        {
            "type": t.type,
            "description": t.description,
            "classifier_hints": t.classifier_hints,
            "extract_fields": t.extract_fields,
            "approve": t.approve,
            "decline": t.decline,
        }
        for t in types
    ]


def _main() -> None:
    import argparse
    import json
    import sys

    parser = argparse.ArgumentParser(
        description="Load and inspect the approval-types YAML config."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser(
        "list",
        help="Emit the configured types as JSON (one entry per type).",
    )
    p_list.add_argument(
        "--yaml",
        required=True,
        help="Path to the approval_types.yaml config.",
    )

    p_render = sub.add_parser(
        "render",
        help="Emit the prompt-fragment text the classifier inlines.",
    )
    p_render.add_argument(
        "--yaml",
        required=True,
        help="Path to the approval_types.yaml config.",
    )

    args = parser.parse_args()
    types = load(Path(args.yaml))

    if args.cmd == "list":
        print(json.dumps(_types_to_jsonable(types), indent=2))
        return

    if args.cmd == "render":
        sys.stdout.write(render_for_prompt(types))
        sys.stdout.write("\n")
        return


if __name__ == "__main__":
    _main()
