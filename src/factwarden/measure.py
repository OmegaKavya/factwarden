"""Run a fact's command and read the value out of its output."""
import os
import signal
import subprocess
from decimal import Decimal, InvalidOperation

from factwarden.match import number
from factwarden.text import clean


# Meant for the tool's own requests to GitHub. Other programs start without them.
TOKENS = ("GH_TOKEN", "GITHUB_TOKEN")
# Set by git for its hooks. Any git command that inherits them works on the commit
# in progress, whichever folder it runs in.
HOOK = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX")


class MeasureError(Exception):
    pass


def to_number(text):
    """The number a command printed, or None. Unlike text written for readers,
    this may be '1e3' or '007'."""
    value = number(text)
    if value is None:
        try:
            value = Decimal(text.strip())
        except InvalidOperation:
            return None
    return value if value.is_finite() else None


def measure(fact, root, timeout):
    """Return the measured value as printed. Raise MeasureError otherwise."""
    status, out, err = _run(fact, root, timeout)
    if status != 0:
        last = (err.strip() or out.strip() or "no output").splitlines()[-1]
        raise MeasureError(f"the command exited with status {status}: {last}")

    if fact.extract:
        found = {match.group(1) for match in fact.extract.finditer(out)} - {None}
        if not found:
            raise MeasureError(f"extract {fact.extract.pattern!r} matched nothing in the output")
        if len(found) > 1:
            raise MeasureError(f"extract matched different values: {', '.join(sorted(found))}")
        value = found.pop().strip()
    else:
        value = out.strip()

    # As the places are read, or the two could differ in ways no reader sees.
    value = clean(value).strip()
    if not value:
        raise MeasureError("the command printed nothing")
    if fact.numeric and to_number(value) is None:
        raise MeasureError(f"expected one number, got {value[:80]!r}; use extract to pick it out")
    return value


def _run(fact, root, timeout):
    environment = {name: value for name, value in os.environ.items()
                   if name not in HOOK and (fact.github_token or name not in TOKENS)}
    # The command gets its own process group. Killing only the shell would leave
    # its children running and holding the output pipe open past the timeout.
    process = subprocess.Popen(
        fact.run, shell=True, cwd=root, env=environment, text=True, errors="replace",
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        start_new_session=True,
    )
    try:
        out, err = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill(process)
        raise MeasureError(f"the command took longer than {timeout:g} seconds") from None
    except BaseException:
        _kill(process)
        raise
    return process.returncode, out, err


def _kill(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (AttributeError, OSError):
        # The group may be gone, or hold only a finished shell, which macOS
        # reports as a refusal.
        process.kill()
    # A child that left the group can still hold the pipe, so do not wait for long.
    try:
        process.communicate(timeout=2)
    except subprocess.TimeoutExpired:
        pass
