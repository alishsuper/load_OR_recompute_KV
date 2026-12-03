"""docs/NAMES.md for the tests (12-03): the task register (data/task_queue.json) names each runner and launcher as it was named
when the task ran, so a test that checks a register row accepts either the file's current name or its task-era name."""
import os
import re

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROW = re.compile(r"^\| `([^`]+)` \| T[0-9]+[a-z]? \| `([^`]+)` \|", re.M)


def either(basename):
    """{basename, its task-era basename} -- the second only if docs/NAMES.md lists a rename."""
    out = {basename}
    for new, old in ROW.findall(open(os.path.join(REPO, "docs", "NAMES.md")).read()):
        if os.path.basename(new) == basename:
            out.add(os.path.basename(old))
    return out


def names(text, basename):
    """True when `text` mentions the file under either name."""
    return any(n in text for n in either(basename))
