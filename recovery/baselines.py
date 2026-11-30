"""Decision functions with the same signature as the agent: view -> (action, reason, message)."""

from recovery.policy import aging_rule, expected


def rules(v):
    return aging_rule(v), "aging rule: days overdue only", None


def reference(v):
    return expected(v), "labelled answer", None


def scan_rules(v):
    """Stronger baseline: every rule in the crib policy that can be read from structured fields
    (scans, transfer requests, worker status, safety flag, days), but no reading of messages."""
    return expected(dict(v, messages=[])), "policy rules on scans and fields, messages ignored", None
