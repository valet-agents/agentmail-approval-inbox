#!/usr/bin/env python3
# Vendored from agentmail-to/agentmail-approval-inbox (MIT).
# Original: python/actions.py
# https://github.com/agentmail-to/agentmail-approval-inbox/blob/main/python/actions.py
#
# This file is the upstream side-effect runner, verbatim, plus an
# argparse CLI at the bottom that re-implements the same three actions
# (forward / webhook POST / templated-reply with `{field}` interpolation)
# against the `agentmail` CLI on PATH instead of the upstream
# `agentmail_client` SDK object.
#
# The CLI shape is:
#
#   python3 skills/approval/actions.py exec \
#     --decision approve \
#     --type refund_request \
#     --request-json '{"summary": "...", "fields": {"amount_usd": "49"}}' \
#     --yaml skills/approval/types.example.yaml \
#     --inbox approve@<sub>.agentmail.to \
#     --source-message-id msg_XXX \
#     --source-sender alice@customer.example \
#     --decided-text "approve"
#
# Output: JSON list of human-readable confirmation strings on stdout.
"""
Side-effect actions that fire after the user decides on a request.

Supported per type config:
  forward_to:      email address — forwards the original email to this address
  webhook:         URL — POSTs the request JSON
  reply_to_sender: string template — reply to the original sender's thread
                   (supports {field_name} interpolation from the extracted fields)
"""

import json
import re
import urllib.error
import urllib.request


def _interpolate(template: str, fields: dict) -> str:
    """Replace {key} with fields[key], unbraced for missing keys."""
    def replace(m):
        key = m.group(1)
        return str(fields.get(key, "")) or "(unspecified)"
    return re.sub(r"\{(\w+)\}", replace, template)


def _post_webhook(url: str, payload: dict) -> bool:
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10):
            pass
        return True
    except Exception as e:
        print(f"  ! webhook failed: {e}")
        return False


def fire(*, agentmail_client, inbox, request_row: dict, type_config,
         decision: str, decision_args: dict | None = None) -> list[str]:
    """Run the configured side-effect actions for the decision.
    Returns a list of human-readable confirmations to include in the user ack."""
    actions_block = type_config.approve if decision == "approve" else type_config.decline
    fields = json.loads(request_row.get("fields_json", "{}") or "{}")
    confirmations: list[str] = []

    # 1. forward_to
    forward_to = actions_block.get("forward_to")
    if forward_to:
        try:
            agentmail_client.inboxes.messages.forward(
                inbox.inbox_id, request_row["source_message_id"],
                to=[forward_to],
                text=(
                    f"[Approval inbox - {decision.upper()}]\n\n"
                    f"Type: {request_row['type']}\n"
                    f"Summary: {request_row['summary']}\n"
                    f"Decided by: {decision}\n\n"
                    f"Fields: {json.dumps(fields, indent=2)}\n\n"
                    f"Original email forwarded below."
                ),
            )
            confirmations.append(f"forwarded to {forward_to}")
        except Exception as e:
            print(f"  ! forward failed: {e}")
            confirmations.append(f"forward to {forward_to} FAILED ({e})")

    # 2. webhook
    webhook = actions_block.get("webhook")
    if webhook:
        ok = _post_webhook(webhook, {
            "request_id": request_row["id"],
            "type": request_row["type"],
            "decision": decision,
            "summary": request_row["summary"],
            "fields": fields,
            "source_sender": request_row.get("source_sender", ""),
            "decided_text": (decision_args or {}).get("text", ""),
        })
        confirmations.append(f"webhook {'fired' if ok else 'FAILED'}")

    # 3. reply_to_sender
    reply_template = actions_block.get("reply_to_sender")
    if reply_template:
        sender = request_row.get("source_sender", "")
        if not sender:
            confirmations.append("reply_to_sender skipped (no source sender on record)")
        else:
            try:
                # Interpolate fields into the template
                merged = {**fields,
                          "decision": decision,
                          "reason": (decision_args or {}).get("reason", ""),
                          "changes_text": (decision_args or {}).get("changes_text", "")}
                body = _interpolate(reply_template, merged)
                agentmail_client.inboxes.messages.reply(
                    inbox.inbox_id, request_row["source_message_id"],
                    text=body,
                )
                confirmations.append(f"replied to {sender}")
            except Exception as e:
                print(f"  ! reply_to_sender failed: {e}")
                confirmations.append(f"reply to {sender} FAILED ({e})")

    if not confirmations:
        confirmations.append("(no side-effect actions configured for this decision)")

    return confirmations


# ---------------------------------------------------------------------------
# CLI shim — added by the Valet port.
#
# The upstream `fire()` above takes an `agentmail_client` Python SDK object
# that does not exist in the Valet runtime. The CLI re-implements the same
# three side-effects against the `agentmail` CLI on PATH, plus the same
# pure-stdlib webhook POST.
# ---------------------------------------------------------------------------

def _agentmail_forward(*, inbox: str, source_message_id: str,
                       to: str, note: str) -> tuple[bool, str]:
    import os
    import subprocess
    try:
        env = {**os.environ, "PAGER": "cat"}
        subprocess.run(
            [
                "agentmail", "--format", "json", "messages", "forward",
                "--inbox", inbox,
                "--id", source_message_id,
                "--to", to,
                "--text", note,
            ],
            check=True, capture_output=True, text=True, env=env,
        )
        return True, ""
    except FileNotFoundError:
        return False, "agentmail CLI not found on PATH"
    except subprocess.CalledProcessError as e:
        return False, (e.stderr or e.stdout or str(e)).strip()


def _agentmail_reply(*, inbox: str, source_message_id: str,
                     text: str) -> tuple[bool, str]:
    import os
    import subprocess
    try:
        env = {**os.environ, "PAGER": "cat"}
        subprocess.run(
            [
                "agentmail", "--format", "json", "messages", "reply",
                "--inbox", inbox,
                "--id", source_message_id,
                "--text", text,
            ],
            check=True, capture_output=True, text=True, env=env,
        )
        return True, ""
    except FileNotFoundError:
        return False, "agentmail CLI not found on PATH"
    except subprocess.CalledProcessError as e:
        return False, (e.stderr or e.stdout or str(e)).strip()


def _exec_cli(args) -> list[str]:
    """CLI version of fire() that talks to the agentmail CLI on PATH."""
    from pathlib import Path

    # Lazy-import the loader so `--help` works without pyyaml.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "types_config",
        Path(__file__).resolve().parent / "types_config.py",
    )
    types_config = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(types_config)  # type: ignore[union-attr]

    types = types_config.load(Path(args.yaml))
    type_config = types_config.find(types, args.type)
    if type_config is None:
        return [f"unknown type {args.type!r} (not in {args.yaml})"]

    request = json.loads(args.request_json)
    fields = request.get("fields", {}) or {}
    summary = request.get("summary", "")

    actions_block = (
        type_config.approve if args.decision == "approve" else type_config.decline
    )
    confirmations: list[str] = []

    # 1. forward_to
    forward_to = actions_block.get("forward_to")
    if forward_to:
        note = (
            f"[Approval inbox - {args.decision.upper()}]\n\n"
            f"Type: {args.type}\n"
            f"Summary: {summary}\n"
            f"Decided by: {args.decision}\n\n"
            f"Fields: {json.dumps(fields, indent=2)}\n\n"
            f"Original email forwarded below."
        )
        ok, err = _agentmail_forward(
            inbox=args.inbox,
            source_message_id=args.source_message_id,
            to=forward_to,
            note=note,
        )
        if ok:
            confirmations.append(f"forwarded to {forward_to}")
        else:
            confirmations.append(f"forward to {forward_to} FAILED ({err})")

    # 2. webhook
    webhook = actions_block.get("webhook")
    if webhook:
        ok = _post_webhook(webhook, {
            "type": args.type,
            "decision": args.decision,
            "summary": summary,
            "fields": fields,
            "source_sender": args.source_sender,
            "decided_text": args.decided_text or "",
        })
        confirmations.append(f"webhook {'fired' if ok else 'FAILED'}")

    # 3. reply_to_sender
    reply_template = actions_block.get("reply_to_sender")
    if reply_template:
        if not args.source_sender:
            confirmations.append("reply_to_sender skipped (no source sender on record)")
        else:
            merged = {**fields,
                      "decision": args.decision,
                      "reason": args.reason or "",
                      "changes_text": args.changes_text or ""}
            body = _interpolate(reply_template, merged)
            ok, err = _agentmail_reply(
                inbox=args.inbox,
                source_message_id=args.source_message_id,
                text=body,
            )
            if ok:
                confirmations.append(f"replied to {args.source_sender}")
            else:
                confirmations.append(
                    f"reply to {args.source_sender} FAILED ({err})"
                )

    if not confirmations:
        confirmations.append("(no side-effect actions configured for this decision)")

    return confirmations


def _main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description=(
            "Fire the configured side-effect actions for an approval-inbox "
            "decision. Talks to the `agentmail` CLI on PATH."
        ),
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_exec = sub.add_parser("exec", help="Fire the configured action.")
    p_exec.add_argument(
        "--decision", required=True, choices=["approve", "decline"],
        help="Which action block to fire (approve or decline).",
    )
    p_exec.add_argument(
        "--type", required=True,
        help="Configured type name (must match a type in --yaml).",
    )
    p_exec.add_argument(
        "--request-json", required=True,
        help=(
            'JSON blob for the request, shaped like '
            '\'{"summary": "...", "fields": {"k": "v"}}\'. '
            "Fields are used for `{field}` template interpolation."
        ),
    )
    p_exec.add_argument(
        "--yaml", required=True,
        help="Path to approval_types.yaml.",
    )
    p_exec.add_argument(
        "--inbox", required=True,
        help="The agent's inbox email or inbox_id (passed to `agentmail`).",
    )
    p_exec.add_argument(
        "--source-message-id", required=True,
        help="The original requester's message id (used by forward and reply).",
    )
    p_exec.add_argument(
        "--source-sender", default="",
        help="The original requester's email address.",
    )
    p_exec.add_argument(
        "--decided-text", default="",
        help="The verbatim text of the approver's decision (for the webhook).",
    )
    p_exec.add_argument(
        "--reason", default="",
        help="Optional decline reason (used in `{reason}` template interpolation).",
    )
    p_exec.add_argument(
        "--changes-text", default="",
        help=(
            "Optional changes text from a 'changes' decision (used in "
            "`{changes_text}` template interpolation)."
        ),
    )

    args = parser.parse_args()

    if args.cmd == "exec":
        confirmations = _exec_cli(args)
        print(json.dumps(confirmations, indent=2))
        return


if __name__ == "__main__":
    _main()
