"""Helpers for tests that start and end VERIFY reviews through verify-state.py."""
import re


def start(runner, *flags):
    """Start a review; its id, and the full output."""
    result = runner("review-start", *(flags or ("--full",)))
    if result.returncode != 0:
        raise AssertionError(f"review-start failed: {result.stdout}{result.stderr}")
    return re.search(r"^review ([0-9a-f]{16}) ", result.stdout, re.M).group(1), result.stdout


def end(runner, review_id, verdict="READY", reviewer="native"):
    result = runner("review-end", review_id, verdict, "--reviewer", reviewer, "--read-list", "none")
    if result.returncode != 0:
        raise AssertionError(f"review-end failed: {result.stdout}{result.stderr}")


def reviewed(runner, *flags, verdict="READY", reviewer="native"):
    """review-start followed by review-end; returns the review id."""
    review_id, _ = start(runner, *flags)
    end(runner, review_id, verdict=verdict, reviewer=reviewer)
    return review_id
