# factwarden

A project says the same thing in many places. The README says "395 tests", so does the badge, the
website, the PDF someone downloads and your GitHub profile. Then the number changes and one of them
is forgotten.

`factwarden` reads one config file that lists each fact, the command that measures it, and every place
that repeats it. It runs the command, reads the places, and exits with status 1 naming the exact place
that is wrong. It reads:

- text files, including badge URLs inside them
- compiled PDFs, and whether a PDF is older than the source it was built from
- live web pages, and PDFs served from a URL
- GitHub profile READMEs, repository READMEs and profile bios

It never edits anything.

> **Only run a config you trust.** The `run` lines are shell commands and run as you, like a Makefile.
> `factwarden --list` prints them without running anything, with control and invisible characters
> spelled out so that nothing can hide. Text that is fetched is only searched, never executed.

Why it exists, with a real case it found: [One forgotten line in a README, 18 releases later](https://dev.to/omega_kavya/one-forgotten-line-in-a-readme-18-releases-later-43gd).

## Stale versions fixed in other projects

Each of these READMEs told people to use an old version, and each project merged the fix:

| Project | Stars | What was stale | Fix |
|---|---|---|---|
| [axios](https://github.com/axios/axios) | ![Stars](https://img.shields.io/github/stars/axios/axios?label=) | both CDN examples loaded 1.20.0, not 1.23.0 | [#11641](https://github.com/axios/axios/pull/11641) |
| [html5-boilerplate](https://github.com/h5bp/html5-boilerplate) | ![Stars](https://img.shields.io/github/stars/h5bp/html5-boilerplate?label=) | the "latest stable release" link gave 9.0.0, not 9.0.1 | [#3523](https://github.com/h5bp/html5-boilerplate/pull/3523) |
| [SwiftLint](https://github.com/realm/SwiftLint) | ![Stars](https://img.shields.io/github/stars/realm/SwiftLint?label=) | both pre-commit examples used 0.57.1, not 0.65.1 | [#7037](https://github.com/realm/SwiftLint/pull/7037) |
| [rumdl](https://github.com/rvben/rumdl) | ![Stars](https://img.shields.io/github/stars/rvben/rumdl?label=) | the Docker example that pins a version used 0.3.0, not 0.4.4 | [#1158](https://github.com/rvben/rumdl/pull/1158) |
| [accessibility-alt-text-bot](https://github.com/github/accessibility-alt-text-bot) | ![Stars](https://img.shields.io/github/stars/github/accessibility-alt-text-bot?label=) | all three examples used 1.7.2, not 1.8.1 | [#135](https://github.com/github/accessibility-alt-text-bot/pull/135) |

`factwarden` found the one in SwiftLint. The other four were found without it and used to test it afterwards:
on all five READMEs it reports every example in the table as `WRONG` before the fix, and `ok` after it.

## Install

Needs Python 3.11 or newer, on macOS or Linux. In a virtual environment:

```console
$ pip install git+https://github.com/OmegaKavya/factwarden@v0.3.0
$ factwarden --help
```

## Try it

From a clone of this repository:

```console
$ python3 -m venv .venv && .venv/bin/pip install -q .
$ cp -R examples/birdlist /tmp/birdlist && python3 /tmp/birdlist/build_guide.py
$ python3 -m http.server 8765 --bind 127.0.0.1 --directory /tmp/birdlist/site >/dev/null 2>&1 &
$ .venv/bin/factwarden /tmp/birdlist/facts.toml
species = 12
  ok         README.md:5  'field list of 12 species'
  ok         README.md:3  'badge/species-12-blue'
  ok         guide.pdf page 1  'describes 12 species'
  ok         http://127.0.0.1:8765/  '10+ species'
  ok         http://127.0.0.1:8765/ line 6  'content="A field list of 12 species.'
release = 2.3.0
  ok         README.md:5  'Current release: 2.3.0'
  ok         guide.pdf page 1  'field guide, release 2.3.0'

0 problems, 7 ok
```

Now add a species and see what the change made false:

```console
$ echo "Common swift,air" >> /tmp/birdlist/species.csv
$ .venv/bin/factwarden --only species /tmp/birdlist/facts.toml
species = 13
  WRONG      README.md:5  'field list of 12 species' should say 13
  WRONG      README.md:3  'badge/species-12-blue' should say 13
  WRONG      guide.pdf page 1  'describes 12 species' should say 13
  ok         http://127.0.0.1:8765/  '10+ species'
  WRONG      http://127.0.0.1:8765/ line 6  'content="A field list of 12 species.' should say 13

4 problems, 1 ok
```

"10+ species" is still true, so it still passes. `kill %1` stops the web server.

## The config

`factwarden` reads `facts.toml` in the current directory, or the file you name. Commands run in the
config's directory, and file paths start there.

```toml
[settings]              # optional
command_timeout = 120   # seconds
fetch_timeout = 20

[[fact]]
id = "tests"
run = "python -m pytest -q --collect-only"
extract = '(\d+) tests collected'      # optional, when the command prints more than the value

[[fact.place]]
file = "README.md"
find = "{value} tests"

[[fact.place]]
file = "README.md"
find = "badge/tests-{value}%20passing"

[[fact.place]]
pdf = "docs/handbook.pdf"
source = "docs/handbook.tex"           # optional, fails if the PDF is older than this
find = "{value} automated tests"

[[fact.place]]
url = "https://example.com/"
find = "{value}+ tests"
floor_within = 100

[[fact.place]]
github_readme = "octocat"
find = "{value} tests"

[[fact]]
id = "release"
type = "text"                          # compared as text; the default is "number"
run = "git describe --tags --abbrev=0"

[[fact.place]]
github_bio = "octocat"
find = "now at {value}"
```

Each place names one of `file`, `pdf`, `url`, `github_readme` (a user, or `owner/repo`) or
`github_bio`, and one of:

- `find`: the words around the fact, with `{value}` where it stands. A sentence that a PDF or page
  wraps, or hyphenates at the end of a line, is still found, and so is one with other capitals.
- `regex`: a Python regular expression with one group around the value, matched exactly as written.

Both search what a reader sees, not the markup. Markdown files, HTML files, live pages and GitHub READMEs
are turned into plain text first: bold, code and links leave their words, comments and struck text go,
footnote marks in Markdown go, and a table row is one line with its cells divided by `|`, as in
`find = "| Tests | {value} |"`. The link and image addresses of a Markdown document are searched too, so
a badge URL is found. `raw = true` searches the source of a file or page instead. In Markdown, a `find`
with nothing but markup around the value, such as `**{value}**`, is refused, since it would match the value
anywhere; use `raw = true` for it. Any other file is searched as it stands. There a `<b>`, `**` or quote that
touches the value makes it unclear or wrong unless `find` spells it out, and a sentence may run on over
several comment lines that start with the same sign, such as `#` or `//`.

A Markdown line that starts with an HTML comment is raw HTML as a whole: in `<!-- n --> **418** tests` the
stars stay, on GitHub too. Put the comment on a line of its own.

A sentence ends with its block: "2026" at the end of one paragraph and "Tests" in the next heading are
not "2026 tests". For a number and its label in separate blocks write an empty line between them:
`find = "{value}\n\ntests"`, in double quotes.

Every match in a place is checked, not only the first. With `find`, a figure that is not a plain number
is reported too: "Tests: about 395" or "395k tests" beside a correct "418 tests".

**Numbers** compare by value: `1,418`, `1'418`, `1_418` and `14,18,000` (Indian grouping) are read
whole. If a page shows a rounded number, have the command print it rounded.

**Unclear text never passes.** `find = "Tests: {value}"` does not accept "Tests: 418k", "Tests: 418 %"
or "Tests: 418 - 500", and `find = "{value} tests"` does not accept "1 418 tests" or "over 418 tests": the
418 there may not be the number the text states. These are reported as `UNCLEAR`. Write more of the
surrounding text, such as `"Tests: {value}k"` or `"all {value} tests"`, to say how it should be read.
This applies to `regex` too. "About 418", "~418", "$418", an emoji beside the number and a spaced
"> 418" (a quotation, or a path of menus) pass. `1.418` is unclear unless the command prints exactly that, because it is a
thousand to some readers.

**Text values** (`type = "text"`) may hold spaces and signs, such as `Ada Lovelace` or `C++`, and compare
exactly. They are unclear when the text goes on: `MIT` in "MIT No Attribution", or `1.4.2` in
"1.4.2-rc1" or "1.4.2 beta". The date in "1.4.2 - 2026-03-04" and the "+" of "3.11+" are fine. Ordinary words after the known ones, such as "Release notes" for
`find = "Release {value}"`, are printed as `ignored` when the place also holds a real value, and are
`WRONG` when it does not.

**Floors.** `floor_within = 100` is for claims like "395+ tests". The claim must not be above the
measured number, nor more than 100 below it.

**Pinned on purpose.** An install command should follow the release, while an example kept so that others can
repeat a result should not. Give the example a place of its own, with enough of its words to tell it apart:

```toml
[[fact.place]]
file = "README.md"
find = "rev: {value}"

[[fact.place]]
file = "README.md"
find = "To repeat the 2024 benchmark: rev: {value}"
pinned = "0.57.1"
```

It is printed as `pinned`, and the other places in the same file leave it alone. If somebody updates it along
with the rest, it is `WRONG`. A pin holds for one value: when its words match more than one, they are `UNCLEAR`.
Words after the value can tell two snippets apart too, also on the next lines, as in
`find = "rev: {value} hooks: - id: lint"`. A place with `raw = true` needs a pin with `raw = true`.

**Web pages** are read without scripts, `<noscript>` and elements marked `hidden` or `display: none`. A
raised digit after a number is written with `^`, so a footnote reads `418^1 tests`; use
`find = "{value}^1 tests"` for it. Use `raw = true` for a meta description, a badge URL or a script file.

**GitHub** text comes from the public API. Set `GH_TOKEN` or `GITHUB_TOKEN` to avoid its low limit
for anonymous requests. The commands in your config do not get either variable. For one that needs it,
such as a `gh` call, add `github_token = true` to its fact; `--list` then says so. This limits accidents,
not a hostile config, which could look for the token elsewhere.

## What counts as a problem

| Printed | Meaning |
|---|---|
| `WRONG` | the place states another value |
| `UNCLEAR` | something next to the value could change what it says |
| `OLD` | the PDF was built before its source last changed |
| `NOT FOUND` | nothing in the place matches, so the fact was removed or reworded |
| `UNREADABLE` | the file is missing, the page did not answer in full, the PDF has no text, or git could not say how old it is |
| `FAILED` | the command failed, timed out or printed no usable value, so none of its places were checked |
| `ERROR` | the tool itself failed on this place or command; the others are still checked |

After 20 lines with the same result a place prints only how many more there are; they still count.

Exit status is 0 when everything agrees, 1 when there is a problem and 2 when the config cannot be
used. An unknown key in the config is an error, so a typo cannot switch a check off.

Three more words are printed and are not problems: `pinned`, `skipped` and `ignored`. `--offline` skips live pages
and GitHub text and says how many it skipped. `--only ID` checks one fact.

## Before each commit

With [pre-commit](https://pre-commit.com), add this to `.pre-commit-config.yaml` and run `pre-commit install`:

```yaml
repos:
  - repo: https://github.com/OmegaKavya/factwarden
    rev: v0.3.0
    hooks:
      - id: factwarden
        # args: [docs/facts.toml]   # when the config is not ./facts.toml
```

A commit that leaves a listed fact stale is then refused. The hook runs with `--offline`, because a live page
keeps the old value until you deploy: check those with the GitHub Action below. Every command in the config runs
at each commit. To leave out a slow one, name the facts to check, as in `args: [--only, tests, --only, version]`.

- pre-commit puts its own Python first, so `python -m pytest` in a `run` line does not find your project's
  packages and the fact is `FAILED`. Name yours, as in `.venv/bin/python -m pytest`.
- A version read from a git tag is still the old one while you commit the text for the new one. Read it from a
  file such as `pyproject.toml`, or leave that fact out of the hook.
- The hook sees your staged changes only. If you stage a PDF but not all the changes to its source, it is `OLD`,
  as it was built from text that is not in the commit. Stage the rest of the source, or stash it and rebuild.
- pre-commit writes unstaged changes back with new file times, so a PDF you left out can be `OLD` at the next
  commit. Rebuild it.

## GitHub Action

```yaml
on:
  push:
  schedule:
    - cron: "0 6 * * 1"     # live pages can go stale without a commit

permissions:
  contents: read

jobs:
  facts:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0    # needed when a pdf names its source
      - uses: OmegaKavya/factwarden@v0.3.0
        with:
          config: facts.toml
```

The two inputs are `config`, the path to the config file (default `facts.toml`), and `github-token`, used
to read public GitHub text (default the job's own token). The tool itself only reads
with it, so `contents: read` is enough.

The action installs its libraries from a list locked by hash, so a new release of one of them cannot
change what runs in your job. To lock the action itself too, use the full commit hash of a release
instead of its tag.

Install whatever your commands need in an earlier step. The action finds or installs its own Python 3.11
or newer without changing the job's. In a `container:` job, a pdf with a `source` also needs
`git config --global --add safe.directory "$GITHUB_WORKSPACE"` first. Do not use it with
`pull_request_target`: a pull request could then run its own commands with your repository's secrets.

## Claude Code skill

`skills/factwarden/SKILL.md` teaches Claude Code to run the check and propose the fixes, asking before
it changes anything. Copy the folder into your project:

```console
$ mkdir -p .claude/skills && cp -R path/to/this/repo/skills/factwarden .claude/skills/
```

## What it does not do

- It only checks places you list. A copy nobody listed stays unseen.
- It compares values, not meaning. A paragraph can be out of date with every number right.
- It does not run JavaScript. For text a script writes into the page, point `url` at the script or
  data file and use `raw = true`.
- It does not apply style sheets, so text hidden by a CSS class counts as visible.
- It cannot read scanned PDFs or text inside images. PDFs do not mark raised digits: a footnote after
  418 reads as 4181, and is reported as wrong.
- It judges the text next to the value, not the sentence. "About 418 tests" and "418 of 500 tests" pass
  for 418.
- When a place holds one right value, a stale one said in other words goes unseen: "395 automated tests"
  or "three hundred tests" for `find = "{value} tests"`, or "Tests are 395" for `"Tests: {value}"`. Give
  each wording its own place. If no wording is left that matches, the place is `NOT FOUND`.
- Only the value next to the known words is judged. In "rev: 1.4.2 (benchmark), 1.4.0 (install)" a place with
  `find = "rev: {value}"` says nothing about 1.4.0, whether 1.4.2 is right or pinned.
- `find = "{value}"` alone with `type = "text"` finds only the right value, so it cannot report a stale one.
- Known words are looked for as whole words: `find = "v{value}"` does not see "projectv1.4.1".
- Chinese, Japanese, Korean, Thai and similar scripts do not divide words as English does, so there known
  words are also found inside longer ones. A letter of such a script that touches the value makes it unclear,
  since it may mean "over" or "to". Write it in `find`, on both sides, as in `"有{value}个测试"`.
- Only a date written as 2026-03-04 is known as a date. "1.4.2 - 4 March 2026" is unclear.
- "Tests > 418" passes for 418, although it may state a limit.
- In Markdown only comments and struck text are left out. Text inside tags such as `<script>` or
  `<template>` counts as visible, so that a tag somebody forgot to close cannot hide the rest.
- A number and its label in separate blocks or table cells are not seen by a `find` that joins them with a
  space, so a stale one there is missed when the place also holds a right value.
- When `find` or `regex` spells out markup in raw text, what stands after that markup is not judged:
  `<b>{value}</b>` accepts "<b>418</b>k".
- `ignored` lines do not fail the run. Read them once when you add a place: a stale name in small
  letters, as in "written in rust" beside "written in C++", ends up there.
- A page sent without its length, over a connection that breaks, cannot be told from a complete one.
- In a pipeline such as `pytest | tail -1` the shell reports only the last command's status. Use
  `extract` so that unexpected output fails instead of passing.
- When git holds both files unchanged, a PDF's age is judged by commit time. If a rebuild gives a
  byte-identical PDF there is nothing to commit, and it stays `OLD`; remove `source` in that case.

## Development

```console
$ .venv/bin/pip install -e '.[test]'
$ .venv/bin/python -m pytest
```

The tests use a web server on this machine and never the internet.

## License

[MIT](LICENSE)
