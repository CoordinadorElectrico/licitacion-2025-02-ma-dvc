"""Invariantes estructurales de la política y los hooks de autoría."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.git.check_authorship import Identity, load_policy

pytestmark = pytest.mark.architecture
ROOT = Path(__file__).resolve().parents[2]
POLICY = ROOT / "config" / "governance" / "authorship.toml"
PRE_COMMIT = ROOT / ".pre-commit-config.yaml"


def test_authorship_policy_preserves_cutoff_and_canonical_identity() -> None:
    policy = load_policy(POLICY)

    assert policy.enforcement_start_commit == "cdb85b968a33b303d569a978c65c6e6e44b2080e"
    assert policy.release_base_tag == "v0.4.0"
    assert policy.active_identities == (Identity("Alvaro Arteaga", "arteaga.alvaro@outlook.com"),)
    assert Identity("GitHub", "noreply@github.com") in policy.service_committers
    assert {item.casefold() for item in policy.denylist.names} >= {
        "openai",
        "codex",
        "phase 11 builder",
        "test",
    }
    assert "example.invalid" in policy.denylist.email_domains


def test_pre_commit_enforces_local_identity_and_outgoing_range() -> None:
    config = PRE_COMMIT.read_text(encoding="utf-8")

    for fragment in (
        "git-authorship-local",
        "check-local",
        "git-authorship-outgoing",
        "audit-outgoing --base-ref origin/dev",
        "stages: [pre-push]",
        "always_run: true",
    ):
        assert fragment in config
