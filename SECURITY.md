# Security

Report a problem privately with **Report a vulnerability** on the
[Security tab](https://github.com/OmegaKavya/factwarden/security), not in a public issue. Fixes go into
the latest release only.

What the tool promises:

- Text from files, PDFs, web pages and GitHub is searched, never executed.
- Printed text cannot move the cursor, command a GitHub runner or hold characters that do not show.
- The tool sends the GitHub token only to GitHub's API (or the https address in `GITHUB_API_URL`), and
  never along a redirect.
- A web page that is too large, too slow or damaged is reported, and does not stop the run.

A way around any of these is a vulnerability.

What it cannot promise: the `run` lines of a config are shell commands and run as you. A config from
somebody you do not trust can do anything you can, including find the GitHub token: leaving the token
out of a command's environment prevents accidents, not attacks. A `regex` in the config, and the files
and PDFs of your own project, are not limited in time. Read a config with `factwarden --list` first, and
never use the action with `pull_request_target`.
