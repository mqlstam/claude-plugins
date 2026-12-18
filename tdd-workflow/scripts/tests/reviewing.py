"""The way a READY verdict is reached since 1.22.0: a review of the current contents,
ended READY by its reviewer, then VERIFY's `record`. Tests that need a covering verdict
use this instead of a bare `record`, which no longer writes one."""
import re


def start(runner, *flags):
    """Start a review; its id, and the full output."""
    result = runner("review-start", *(flags or ("--full",)))
    if result.returncode != 0:
        raise AssertionError(f"review-start failed: {result.stdout}{result.stderr}")
    return re.search(r"^review ([0-9a-f]{16}) ", result.stdout, re.M).group(1), result.stdout


def end(runner, review_id, verdict="READY", reviewer="native"):
    result = runner("review-end", review_id, verdict, "--reviewer", reviewer)
    if result.returncode != 0:
        raise AssertionError(f"review-end failed: {result.stdout}{result.stderr}")


def reviewed_record(runner, *flags):
    """review-start, review-end READY, record: the result of `record`."""
    review_id, _ = start(runner, *flags)
    end(runner, review_id)
    return runner("record")
