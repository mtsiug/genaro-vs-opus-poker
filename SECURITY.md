# Security

Please report vulnerabilities privately through GitHub's **Report a vulnerability** button (Security tab of this
repository), not in a public issue.

What this repository does and does not do:

- **No secrets in the repo.** API keys are read only from environment variables (`ANTHROPIC_API_KEY`,
  `OPENAI_API_KEY`), usually from a local `.env` that is git-ignored. Keys are never written to logs: `calls.jsonl`
  records model, cost, token counts, latency and the first 300 characters of each reply, nothing else.
- **Local model server stays local.** The examples start `llama-server` bound to `127.0.0.1`.
- **No telemetry.** The code only calls the Anthropic and OpenAI APIs you configure, and your local server.
- **Spend is capped.** Every run has a hard `budget_usd`; each API call reserves its worst-case cost before it is sent.
- The generated replay HTML runs no external scripts; fonts are embedded.
