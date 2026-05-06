The connector name `agentmail` IS the CLI command on PATH. Never
invoke `npx agentmail-cli`, `agentmail-cli`, or any npm package
name — always just `agentmail`. The CLI is preconfigured with
`AGENTMAIL_API_KEY` from the connector slot, so you do not pass
`--api-key` at the command line.

─── Running commands non-interactively ──────────────────────────

Always invoke the CLI with this shape:

  PAGER=cat agentmail <root-flags> <resource> <subcommand> <subcommand-flags>

Three rules that bite if you get them wrong:

1. Disable the pager. When stdout is a TTY, the CLI may pipe
   output through `$PAGER` (default `less`) and hang waiting for
   keypresses. Prefix every invocation with `PAGER=cat` (or pipe
   to `| cat`).

2. Root flags go BEFORE the resource, subcommand flags go AFTER.
   `--format`, `--debug`, `--yes` / `-y` are root flags on
   `agentmail` itself — placing them after the subcommand makes
   them unknown flags.

3. Always request structured output. Pass `--format json` (single
   envelope) or `--format jsonl` (one record per line, easier to
   pipe). Never parse the human-readable default — it is for
   humans, not agents.

Confirm the exact subcommand surface with
`PAGER=cat agentmail --help` and `PAGER=cat agentmail <resource>
--help` on first use, then cache the resolved shape.

─── Resources you actually use ──────────────────────────────────

  inboxes        List, create, and read inboxes.
  threads        List threads in an inbox; read a single thread.
  messages       List messages in a thread; read a single
                 message; send (start a new thread), reply (in
                 an existing thread), forward (to another
                 address), and mark read.
  webhooks       List, create, and delete webhook subscriptions.

─── First-fire bootstrap ────────────────────────────────────────

On the first webhook fire after deploy (no `inbox_id` in
`MEMORY.md`):

1. List inboxes:

     PAGER=cat agentmail --format json inboxes list

2. If exactly one inbox exists, use it. If none exist, create a
   dedicated approval inbox:

     PAGER=cat agentmail --format json inboxes create \
       --display-name "Approval inbox"

   The CLI returns an inbox with `inbox_id` and `email`. Cache
   both into `MEMORY.md`.

3. If multiple inboxes exist, prefer the one whose username
   contains `approve` or `approval`; otherwise pick the first
   returned and cache it. The user can override by deleting the
   `inbox_id` line in MEMORY and re-firing.

─── Reading a thread ────────────────────────────────────────────

The webhook payload includes the message id and thread id.
Fetch the full thread so you have the full back-and-forth:

  PAGER=cat agentmail --format json threads get \
    --inbox $INBOX_ID \
    --id $THREAD_ID

Pick the latest inbound message (`from` ≠ inbox email) — that's
the one the requester (or approver, in approval-reply mode) just
sent. Strip quoted-reply blocks (lines prefixed with `>`) and
signature blocks before classifying or parsing.

─── Sending the approval-prompt email (NEW thread) ──────────────

When a new inbound matches a configured type and the agent needs
to email the Approver email value (from the Configuration
section at the top of SOUL.md), this is a **new thread**
distinct from the requester's thread — use `messages send`, not
`messages reply`:

  PAGER=cat agentmail --format json messages send \
    --inbox $INBOX_ID \
    --to "$APPROVER" \
    --subject "[approve] $SUMMARY" \
    --text "$PROMPT_BODY"

`$APPROVER` here is the value the agent reads from the
Configuration section in SOUL.md on each fire — not an
environment variable.

The response includes the new `thread_id`. Cache it in
`MEMORY.md` `pending_requests[<msg_id>].prompt_thread_id` so the
approval-reply branch can map a future reply back to this
request.

The body shape is plain text:

  <type>: <summary>

  Fields:
    <field1>: <value1>
    <field2>: <value2>
    ...

  Reply with: approve / decline / defer 7d / edit: <changes>

─── Replying to the original requester (templated reply action) ──

When the approver picks `approve` or `decline` and the matched
type's **On approve:** (or **On decline:**) block in
`skills/approval/types.md` says *"Reply to the requester: ..."*,
the configured template fires as a reply on the **original
requester's thread** — use `messages reply` against the source
`MESSAGE_ID`:

  PAGER=cat agentmail --format json messages reply \
    --inbox $INBOX_ID \
    --id $SOURCE_MESSAGE_ID \
    --text "$INTERPOLATED_TEMPLATE_BODY"

The agent itself reads `skills/approval/types.md`, interpolates
`{field}` placeholders against the stored fields dict, and shells
out to `skills/approval/actions.py` with the fully-resolved
forward / reply / webhook flags — see below.

─── Forwarding to a configured target (forward action) ──────────

When the matched type's **On approve:** (or **On decline:**)
block in `skills/approval/types.md` says *"Forward to ADDR ..."*,
forward the ORIGINAL inbound email to the configured address:

  PAGER=cat agentmail --format json messages forward \
    --inbox $INBOX_ID \
    --id $SOURCE_MESSAGE_ID \
    --to "$FORWARD_TARGET" \
    --text "$FORWARD_NOTE"

Where `$FORWARD_NOTE` is a one-paragraph summary the helper
script generates (decision, type, summary, extracted fields).
Verify the exact subcommand and flags with
`PAGER=cat agentmail messages forward --help` on first use; some
versions name the flag `--forward-to` or only accept a body via
`--text`.

In practice the agent does NOT shell out to forward / reply
directly — it shells out to `skills/approval/actions.py` which
calls these subcommands via the `agentmail` CLI on PATH. The CLI
shapes here are for fallbacks and ad-hoc debugging where the
helper isn't on path.

─── Marking the inbound message read ────────────────────────────

After firing the side-effect, mark the inbound message read so
duplicate webhook fires don't re-trigger:

  PAGER=cat agentmail messages update \
    --inbox $INBOX_ID \
    --id $MESSAGE_ID \
    --remove-label unread

─── Subscribing AgentMail webhooks to the agent ─────────────────

Once after deploy, the user (or the agent on first run) registers
a webhook so AgentMail starts pushing each new email:

  PAGER=cat agentmail webhooks create \
    --url "$AGENT_WEBHOOK_URL" \
    --event message.received

The agent webhook URL is shown in the dashboard after deploy.

─── Hygiene ─────────────────────────────────────────────────────

- The webhook (auto-classification + auto-prompt + auto-action)
  flow is the only path that can fire a side-effect without a
  Slack confirm — and only when the approver replies from the
  Approver email value (from the Configuration section at the
  top of SOUL.md) on a thread we created. Slack force-actions
  always require an in-thread `👍` / "yes" / "apply".
- Always pass `--format json` or `--format jsonl` for parseable
  output.
- Cache the resolved inbox id and email in `MEMORY.md` so
  subsequent webhooks skip discovery.
- Cache `prompt_thread_id` per pending request so approval-reply
  mode can map a thread to its source message in O(1).
- Mark messages read after replying so duplicate webhooks
  de-duplicate cleanly.
- Redact obvious PII when re-posting email contents to a public
  Slack channel (mask the requester's address as
  `m***@example.com`). Full address is fine in a DM with the
  install user.
- Never echo the AgentMail API key in any output, log, or reply.
