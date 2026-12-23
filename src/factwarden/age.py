"""Tell whether a compiled file is older than its source."""
import os
import subprocess

from factwarden.measure import TOKENS


class AgeError(Exception):
    pass


def older(built, source):
    """Whether built was last changed before source.

    A fresh clone gives every file the time of the clone, so commit times are
    used when git holds both files exactly as they are on disk.
    """
    for path in (built, source):
        if not path.exists():
            raise AgeError(f"{path.name} does not exist")
    committed = [_commit_time(path) for path in (built, source)]
    if None in committed:
        return built.stat().st_mtime < source.stat().st_mtime
    return committed[0] < committed[1]


def _commit_time(path):
    """When path was last committed, or None if git does not hold it as it is.
    Git failing to answer is an error: file times would then be a guess."""
    path = path.resolve()
    if not any((folder / ".git").exists() for folder in path.parents):
        return None
    status, _ = _git(path, "ls-files", "--error-unmatch", "--", path.name)
    if status == 1:
        return None
    if status == 0:
        status, changes = _git(path, "status", "--porcelain", "--", path.name)
    if status == 0 and changes:
        return None
    if status == 0:
        status, shallow = _git(path, "rev-parse", "--is-shallow-repository")
    if status == 0 and shallow != "false":
        raise AgeError("cannot tell whether it is older than its source in a shallow clone; "
                       "fetch the full history")
    if status == 0:
        status, time = _git(path, "log", "-1", "--no-show-signature", "--format=%ct", "--", path.name)
    if status != 0 or not time.isdigit():
        raise AgeError(f"cannot tell whether it is older than its source: git failed on {path.name}; "
                       "run 'git status' there to see why")
    return int(time)


def _git(path, *arguments):
    # A git hook sets variables that point git at another folder.
    environment = {name: value for name, value in os.environ.items()
                   if name not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", *TOKENS)}
    try:
        done = subprocess.run(["git", "--literal-pathspecs", *arguments], cwd=path.parent, env=environment,
                              capture_output=True, text=True, errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise AgeError(f"cannot tell whether it is older than its source: git did not run ({error})") from None
    return done.returncode, done.stdout.strip()
