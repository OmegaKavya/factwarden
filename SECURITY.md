# Security

Report a problem privately with **Report a vulnerability** on the
[Security tab](https://github.com/OmegaKavya/factwarden/security), not in a public issue. Fixes go into
the latest release only.

What the tool promises:

- Text from files, PDFs, web pages and GitHub is searched, never executed.
- Printed text cannot move the cursor, hide characters or command a GitHub runner.
- The GitHub token goes only to GitHub's API, never along a redirect, and to a command only when its
  fact sets `github_token = true`.
- A page that is too large, too slow or damaged is reported, and does not stop the run.

A way around any of these is a vulnerability.

What it cannot promise: the `run` lines of a config are shell commands and run as you. A config from
somebody you do not trust can do anything you can. Read it with `factwarden --list` first, and never use
the action with `pull_request_target`.
