# Security

MealMatch is a hackathon prototype. It has no production support or service-level
commitment. Allocation state is in memory and intended for development scenarios.

## Reporting a vulnerability

If GitHub private vulnerability reporting is enabled, use **Security → Report a
vulnerability** in this repository. Otherwise, contact the repository owner through
a private channel you already have. Do not put credentials, personal data, or
exploitable details in a public issue.

Include the affected component, reproduction steps, expected and actual behavior,
and a minimal redacted example. Do not send real recipient contact information.

## Working safely

Keep AWS credentials, OAuth client secrets, `.env` files, and live AgentCore
configuration outside version control. Use narrowly scoped identities for workshop
resource reads and review cloud targets before deploying.

Food rules run in code, but their inputs are declarations and allocation state is
simulated. Real distribution requires a separately validated operational process.
