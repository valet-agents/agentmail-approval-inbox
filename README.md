<p align="center">
  <img src="https://agentmail.to/favicon.ico" alt="AgentMail" height="64" />
</p>

# AgentMail Approval Inbox

Define request types in plain English in `skills/approval/types.md`. The agent matches incoming email, emails you a one-reply prompt, and on approve fires the action you wrote — forward, webhook, or templated reply.

## Prerequisites
- An [AgentMail](https://agentmail.to) account (mint an API key in the dashboard)
- A Slack workspace where you can install the agent's bot and invite it to one channel
- The ability to subscribe an AgentMail webhook to a public URL (the agent's webhook URL is provisioned automatically — you'll paste it into one CLI command after deploy)
- Edit the Configuration section at the top of [`SOUL.md`](SOUL.md) to set your approver email; define request types in [`skills/approval/types.md`](skills/approval/types.md) before deploying. The types file ships with two starter examples (refund and travel approval) — replace or extend them.

<table>
  <tr>
    <td><strong>CHANNELS</strong></td>
    <td><code>slack</code> · <code>webhook</code></td>
  </tr>
  <tr>
    <td><strong>CONNECTORS</strong></td>
    <td><code>agentmail</code></td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <br />
      <a href="https://valet.dev/deploy?from=github.com/valet-agents/agentmail-approval-inbox">
        <img src="https://raw.githubusercontent.com/valet-agents/agentmail-approval-inbox/main/.github/deploy-button.svg" alt="Deploy Agent →" height="40" />
      </a>
      <br /><br />
    </td>
  </tr>
</table>

## How it works

1. AgentMail fires a webhook on every `message.received` event in the agent's dedicated inbox.
2. The agent reads `skills/approval/types.md` and matches the email against the request types you defined there — refunds, vendor invoices, expense reports, hiring decisions, anything. If nothing matches, it's silently discarded.
3. For a match, it extracts the fields you listed under **Extract:** (verbatim from the email — never invented), then emails YOU a one-paragraph approval prompt: subject summarizes what's at stake, body lists the fields, footer says *"Reply approve / decline / defer 7d / edit: <changes>"*.
4. You reply with one word. The agent parses it, re-reads the matched type's **On approve:** (or **On decline:**) instructions from `types.md`, interpolates `{field}` placeholders against the extracted values, and fires the configured action: forward the original email, POST to a webhook, or send a templated reply to the requester. The original requester sees the resolution in-thread.
5. Anytime, @mention the agent's Slack bot to ask what's pending, look up a specific request, or force-approve / force-decline from Slack with a two-step confirm.

## Credits

Ported from the original [AgentMail Approval Inbox](https://github.com/agentmail-to/agentmail-approval-inbox) template by AgentMail. MIT-licensed.
