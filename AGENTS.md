This folder contains the source for a Skilled Agent originally built for the Valet runtime. Changes should follow the Skilled Agent open standard.

Ported from the upstream [AgentMail Approval Inbox](https://github.com/agentmail-to/agentmail-approval-inbox) (MIT). Same product idea — your inbox is your approval queue — re-architected on top of the Valet platform: webhooks instead of polling, MEMORY.md instead of `requests.csv`, Slack as the operator console, dashboard slots instead of `.env` editing.

## Setup

### Connectors

- **agentmail**: The AgentMail CLI, preconfigured with the API key from the connector slot. The connector name `agentmail` IS the CLI command on PATH — invoke it as `agentmail`, never as `npx agentmail-cli` or any npm package name. The agent uses it to list/create the dedicated inbox, list threads, read messages, send the approval-prompt email (NEW thread to APPROVER_EMAIL), reply to the original requester (templated-reply action), and forward the original email (forward action). See `skills/agentmail/SKILL.md` for invocation patterns.

The YAML loader, decision parser, and side-effect runner live under `skills/approval/` — pure-stdlib Python (plus `pyyaml`) vendored verbatim from the upstream AgentMail template:

- `skills/approval/reply_parser.py` — parses the approver's one-line reply (`approve` / `decline` / `defer 7d` / `edit: ...` / emoji). Argparse CLI: `echo "approve" | python3 skills/approval/reply_parser.py`.
- `skills/approval/types_config.py` — loads the YAML config (re-reads on every call so live edits land without restart). Argparse CLI: `python3 skills/approval/types_config.py list --yaml types.yaml` and `... render --yaml types.yaml`.
- `skills/approval/actions.py` — fires the configured side-effect (`forward_to` / `webhook` / `reply_to_sender` with `{field}` interpolation). Argparse CLI: `python3 skills/approval/actions.py exec --decision approve --type ... --request-json ... --yaml ... --inbox ... --source-message-id ... --source-sender ...`. The CLI shells out to the `agentmail` CLI for forward/reply, and uses pure stdlib for the webhook POST.

### Channels

- **slack** (slack): The agent's per-agent Slack bot — your console for the queue. Listens for @mentions and replies in-thread. Three modes: status questions ("what's pending right now?"), lookups ("show me the refund from Alice"), and force-actions ("force-approve the Alice refund"). All force-actions require an explicit two-step confirm. Slack writes use the auto-injected outbound Slack connector.
- **webhook** (webhook): The generic webhook channel. AgentMail pushes each `message.received` event to the agent's webhook URL, and the agent's per-event flow runs on receipt — see `channels/webhook.md`. The webhook handler bifurcates by sender: `APPROVER_EMAIL` on a thread we created → approval-reply mode; anyone else → inbound-request mode.

### Secrets

- **AGENTMAIL_API_KEY** — required. Sign up at agentmail.to, copy the API key from the dashboard, paste it into the connector slot during deploy.
- **APPROVER_EMAIL** — required. Your email — the only address whose replies the agent treats as approvals. The agent sends each approval-prompt email here, watches for your reply, and refuses to fire side-effects from any other sender.
- **TYPES_YAML** — required. Path or contents of the YAML config defining your request types. See `skills/approval/types.example.yaml` for the schema.

The Slack bot is provisioned via OAuth in the dashboard, so no other secrets are required.

### External Setup

1. Sign up for AgentMail at agentmail.to and mint an API key (Settings → API Keys). Paste it into the `AGENTMAIL_API_KEY` slot during deploy. The agent creates its own dedicated approval inbox the first time the webhook fires.
2. Set `APPROVER_EMAIL` to the address you want approval prompts to be sent to. This is also the only address whose replies the agent treats as decisions.
3. Configure the YAML (`TYPES_YAML`). Start from `skills/approval/types.example.yaml`. Add one entry per request type — see *Customizing* below for the schema.
4. Install the agent's Slack bot from the dashboard. Invite it to one channel where you want a window into the queue.
5. After deploy, copy the agent's webhook URL from the dashboard, then run this once from your terminal (with your AgentMail API key in the environment):

   ```sh
   PAGER=cat agentmail webhooks create \
     --url "<agent-webhook-url>" \
     --event message.received
   ```

   AgentMail starts pushing each new email to the agent in real time. Test by sending an email to the agent's inbox address (printed in the agent's first-fire log, or via `agentmail inboxes list`).

## Customizing

The YAML config (`TYPES_YAML`) is the entire surface area for customization. Each entry is one request type:

```yaml
types:
  - type: refund_request
    description: A customer asking for a refund.
    classifier_hints:
      senders: [support@*, billing@*]
      keywords: [refund, "money back", chargeback]
    extract_fields: [customer_email, amount_usd, order_id, reason]
    approve:
      reply_to_sender: |
        Hi,

        Approved your refund request. The refund of {amount_usd} USD will
        appear on your card within 5-10 business days.

        Reference: {order_id}
    decline:
      reply_to_sender: "Declining this refund: {reason} doesn't qualify under our policy."

  - type: vendor_onboarding
    description: A new vendor asking to be onboarded as a paid supplier.
    classifier_hints:
      keywords: ["new vendor", "vendor onboarding", "supplier setup"]
    extract_fields: [company_name, contact_email, payment_terms, services]
    approve:
      forward_to: ap@yourcompany.com
      webhook: https://internal.example.com/vendor/created
    decline:
      reply_to_sender: |
        Hi {contact_email},

        We're not onboarding new vendors at this time. Please re-apply next quarter.
```

Each `type` has:

- **type** — short snake_case name. Stored in `MEMORY.md`, surfaced in Slack, used as the `--type` arg to `actions.py`.
- **description** — natural-language sentence the classifier reads. Be specific.
- **classifier_hints** — `senders` (domain or local-part patterns; `*` is fine) and `keywords` lists. Advisory — the agent still reads the full body. Empty is fine.
- **extract_fields** — list of field names to pull out of the email body. Each becomes a key in `MEMORY.md` `pending_requests[*].fields` and a `{field}` placeholder available to `reply_to_sender` templates. The agent emits `""` for absent fields rather than guessing.
- **approve** / **decline** — side-effect blocks. Any combination of:
  - `forward_to: <email>` — forward the original email to that address with a one-paragraph note.
  - `webhook: <url>` — POST a JSON payload (`{type, decision, summary, fields, source_sender, decided_text}`).
  - `reply_to_sender: <template>` — reply on the original requester's thread. `{field_name}` interpolates from the extracted fields; `{decision}`, `{reason}`, and `{changes_text}` are also available.

Other knobs:

- **Tighten or loosen the OOO regex**: the *Quick Filter* in `channels/webhook.md` ignores out-of-office bounces. Add patterns for languages or templates your inbox sees regularly.
- **Change the source-of-truth address**: `APPROVER_EMAIL` is the single address whose replies count. To allow multiple approvers, extend the webhook handler in `channels/webhook.md` to read from a list and update `MEMORY.md` to record which approver decided each request.
- **Pin a specific inbox**: if your AgentMail account already has multiple inboxes and you don't want auto-creation, pre-populate `MEMORY.md` `inbox_id`. The first-fire bootstrap in `skills/agentmail/SKILL.md` will skip discovery.
- **Drop Slack entirely**: this template defaults to Slack-as-console. If you want a purely email-driven agent, remove the `slack` channel from `valet.yaml`, drop `channels/slack.md`, and trim the *Interactive Workflow* section from `SOUL.md`. The webhook flow runs unchanged.
