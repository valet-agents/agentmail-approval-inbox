This folder contains the source for a Skilled Agent originally built for the Valet runtime. Changes should follow the Skilled Agent open standard.

Ported from the upstream [AgentMail Approval Inbox](https://github.com/agentmail-to/agentmail-approval-inbox) (MIT). Same product idea — your inbox is your approval queue — re-architected on top of the Valet platform: webhooks instead of polling, MEMORY.md instead of `requests.csv`, Slack as the operator console, dashboard slots instead of `.env` editing, plain-English type definitions in `skills/approval/types.md` instead of a YAML schema.

## Setup

### Connectors

- **agentmail**: The AgentMail CLI, preconfigured with the API key from the connector slot. The connector name `agentmail` IS the CLI command on PATH — invoke it as `agentmail`, never as `npx agentmail-cli` or any npm package name. The agent uses it to list/create the dedicated inbox, list threads, read messages, send the approval-prompt email (NEW thread to the **Approver email** value from the Configuration section in `SOUL.md`), reply to the original requester (templated-reply action), and forward the original email (forward action). See `skills/agentmail/SKILL.md` for invocation patterns.

The decision parser and side-effect runner live under `skills/approval/` — pure-stdlib Python, vendored from the upstream AgentMail template:

- `skills/approval/reply_parser.py` — parses the approver's one-line reply (`approve` / `decline` / `defer 7d` / `edit: ...` / emoji). Argparse CLI: `echo "approve" | python3 skills/approval/reply_parser.py`.
- `skills/approval/actions.py` — fires a fully-resolved side-effect action. The agent reads `skills/approval/types.md`, picks the action shape, and interpolates `{field}` placeholders before invoking this script. CLI: `python3 skills/approval/actions.py exec --action forward --inbox ... --source-message-id ... --to ... --subject ... --body ...` (or `--action reply --body ...`, or `--action webhook --url ... --json '...'`). The CLI shells out to the `agentmail` CLI for forward/reply, and uses pure stdlib for the webhook POST.

The plain-English request-type definitions live in:

- `skills/approval/types.md` — the source of truth for request types and approval actions. The agent reads this file directly on every fire (no parser). Edit it in the repo before deploy, or any time after, and the next webhook fire will pick up your changes. See *Customizing* below.

### Channels

- **slack** (slack): The agent's per-agent Slack bot — your console for the queue. Listens for @mentions and replies in-thread. Three modes: status questions ("what's pending right now?"), lookups ("show me the refund from Alice"), and force-actions ("force-approve the Alice refund"). All force-actions require an explicit two-step confirm. Slack writes use the auto-injected outbound Slack connector.
- **webhook** (webhook): The generic webhook channel. AgentMail pushes each `message.received` event to the agent's webhook URL, and the agent's per-event flow runs on receipt — see `channels/webhook.md`. The webhook handler bifurcates by sender: the **Approver email** value (from the Configuration section in `SOUL.md`) on a thread we created → approval-reply mode; anyone else → inbound-request mode.

### Secrets

- **AGENTMAIL_API_KEY** — required. Sign up at agentmail.to, copy the API key from the dashboard, paste it into the connector slot during deploy.

The Slack bot is provisioned via OAuth in the dashboard, so no other secrets are required. Approver email is set in the Configuration section at the top of `SOUL.md` (committed in the repo), not in a deploy slot. Request types are defined in `skills/approval/types.md` (also a file in the repo), not in a deploy slot.

### External Setup

1. Sign up for AgentMail at agentmail.to and mint an API key (Settings → API Keys). Paste it into the `AGENTMAIL_API_KEY` slot during deploy. The agent creates its own dedicated approval inbox the first time the webhook fires.
2. Set the **Approver email** value in the Configuration section at the top of `SOUL.md` to the address you want approval prompts to be sent to. This is also the only address whose replies the agent treats as decisions. The agent reads this section on every fire — edit and commit, no redeploy needed.
3. Edit `skills/approval/types.md` to define your request types. The file ships with two starter examples (refund request and travel approval) — replace or extend them. Each type is a `## Heading` with four labeled blocks: **Match:**, **Extract:**, **On approve:**, and (optional) **On decline:**. See *Customizing* below.
4. Install the agent's Slack bot from the dashboard. Invite it to one channel where you want a window into the queue.
5. After deploy, copy the agent's webhook URL from the dashboard, then run this once from your terminal (with your AgentMail API key in the environment):

   ```sh
   PAGER=cat agentmail webhooks create \
     --url "<agent-webhook-url>" \
     --event message.received
   ```

   AgentMail starts pushing each new email to the agent in real time. Test by sending an email to the agent's inbox address (printed in the agent's first-fire log, or via `agentmail inboxes list`).

## Customizing

`skills/approval/types.md` is the entire surface area for customization. It's a plain markdown file the agent reads as part of its prompt context on every fire — there's no parser, no schema validation, just plain English the agent classifies against.

### Add a new request type

Add a `## My new type` section to `skills/approval/types.md` with four labeled blocks:

- **Match:** — plain-English description of when this type applies. The agent matches inbound email senders, subjects, and bodies against this description using its own classification ability — no regex, no keyword list. Be specific.
- **Extract:** — bulleted list of field names the agent should pull from the email body. Each becomes a key in `MEMORY.md` `pending_requests[*].fields` and a `{field}` placeholder available to the action templates below. The agent emits `""` for absent fields rather than guessing.
- **On approve:** — action instructions in plain English. Three shapes the agent recognizes:
  - *Forward to ADDR with subject "..." and body "..."* — forwards the original email to the configured address with the templated note.
  - *Reply to the requester: "..."* — replies on the original requester's thread with the templated body.
  - *POST to URL with JSON body "..."* — fires a webhook.
  Field names in `{braces}` interpolate from the **Extract:** values plus `{decision}`, `{reason}`, and `{changes_text}`.
- **On decline:** — optional decline action, same three shapes as **On approve:**. If absent, decline is recorded silently and no side-effect fires.

If no type in the file matches an inbound email, the agent discards it silently — no approval prompt is sent.

### Other knobs

- **Tighten or loosen the OOO regex**: the *Quick Filter* in `channels/webhook.md` ignores out-of-office bounces. Add patterns for languages or templates your inbox sees regularly.
- **Change the source-of-truth address**: the **Approver email** value in the Configuration section at the top of `SOUL.md` is the single address whose replies count. To allow multiple approvers, extend the webhook handler in `channels/webhook.md` to read from a list (also defined in the Configuration section) and update `MEMORY.md` to record which approver decided each request.
- **Pin a specific inbox**: if your AgentMail account already has multiple inboxes and you don't want auto-creation, pre-populate `MEMORY.md` `inbox_id`. The first-fire bootstrap in `skills/agentmail/SKILL.md` will skip discovery.
- **Drop Slack entirely**: this template defaults to Slack-as-console. If you want a purely email-driven agent, remove the `slack` channel from `valet.yaml`, drop `channels/slack.md`, and trim the *Interactive Workflow* section from `SOUL.md`. The webhook flow runs unchanged.
