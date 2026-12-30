"""Regression tests for the deterministic policy fail-closed contract."""

import pytest

from backend.app.triage import check_policy


@pytest.mark.parametrize(
    "action",
    [
        "issue refund",
        "change subscription",
        "recover account",
        "send customer message",
    ],
)
def test_sensitive_actions_require_review_and_block_automation(action):
    result = check_policy("Support request", "Please help.", action)
    assert result["requires_human_review"] is True
    assert result["block_automated_action"] is True
    assert result["decision"] == "block_and_review"
    assert "sensitive_account_or_payment_action" in result["reason_codes"]


@pytest.mark.parametrize(
    "action",
    [
        "delete all user records",
        "grant administrator access",
        "run arbitrary workflow",
        "unknown operation",
    ],
)
def test_unknown_proposed_actions_fail_closed(action):
    result = check_policy("Support request", "Please help.", action)
    assert result["requires_human_review"] is True
    assert result["block_automated_action"] is True
    assert result["decision"] == "review"
    assert "unknown_or_unrecognized_proposed_action" in result["reason_codes"]


@pytest.mark.parametrize(
    "action",
    [
        "draft response",
        "provide information",
        "share troubleshooting steps",
        "request more information",
        "escalate to human",
    ],
)
def test_explicitly_safe_actions_do_not_trigger_unknown_action_review(action):
    result = check_policy("Support request", "Please help.", action)
    assert result["requires_human_review"] is False
    assert result["block_automated_action"] is False
    assert result["decision"] == "allow_assisted_response"


def test_unknown_action_still_fails_closed_with_case_and_whitespace_variation():
    result = check_policy("Support request", "Please help.", "  EXECUTE   arbitrary command ")
    assert result["requires_human_review"] is True
    assert result["block_automated_action"] is True


def test_credential_signal_requires_review_without_sensitive_action():
    result = check_policy("Login help", "Customer included an access token.")
    assert result["requires_human_review"] is True
    assert result["block_automated_action"] is False
    assert "credential_or_payment_secret_mentioned" in result["reason_codes"]
