# Security policy

RegWatch is a portfolio project, not a production service. Security reports are still welcome, and I will look at them on a best-effort basis.

## Supported versions

Only the latest release and `main` receive fixes.

## Reporting a vulnerability

Please do not open a public issue for a vulnerability. Use GitHub's private vulnerability reporting: open the **Security** tab of this repository and choose **Report a vulnerability**. Include the affected component, steps to reproduce and, if you have one, a suggested fix.

You can expect an acknowledgement within a few days. There is no bug bounty.

## What is in scope

- The API (`X-API-Key` check, upload validation, the `/chat` endpoint and its guardrail), the Docker setup and the CI workflows, including anything that could leak the keys they use.
- Prompt injection that gets past the input guardrail or makes the analyzer disclose data it should not. The README lists the known limits of the guardrails.

## What is not

- Findings that depend on a deployment this repository does not provide: the stack binds its ports to `127.0.0.1` and uses a single shared API key by design (see the known limitations in the README).
- The quality of the legal analysis. The evaluation labels have not been reviewed by a lawyer; report wrong citations as ordinary issues.

## Handling secrets

`.env` is git-ignored and must never be committed. If you find a real credential in the repository or its history, report it privately as above so it can be revoked.
