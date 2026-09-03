"""Pruebas de la política de autoría Git y contribuciones asistidas."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tools.git.check_authorship import (
    AuthorshipPolicy,
    CommitRecord,
    Identity,
    audit_commit,
    audit_range,
    check_local_identity,
    load_policy,
    write_report,
)

ROOT = Path(__file__).resolve().parents[3]
POLICY_PATH = ROOT / "config" / "governance" / "authorship.toml"
ACTIVE = Identity("Alvaro Arteaga", "arteaga.alvaro@outlook.com")
HISTORICAL = Identity("Alvaro Arteaga", "83927256+AlvaroArteaga@users.noreply.github.com")
GITHUB_AUTHOR = Identity("Alvaro Arteaga", "83927256+AlvaroArteaga@users.noreply.github.com")
GITHUB_COMMITTER = Identity("GitHub", "noreply@github.com")


def _commit(
    *,
    author: Identity = ACTIVE,
    committer: Identity = ACTIVE,
    parents: tuple[str, ...] = ("a" * 40,),
    subject: str = "feat: cambio válido",
    message: str = "feat: cambio válido",
) -> CommitRecord:
    return CommitRecord(
        sha="f" * 40,
        parents=parents,
        author=author,
        committer=committer,
        subject=subject,
        message=message,
    )


def _git(repo: Path, *args: str, env: dict[str, str] | None = None) -> str:
    executable = shutil.which("git")
    if executable is None:
        raise RuntimeError("No se encontró git en PATH.")
    result = subprocess.run(  # noqa: S603
        [executable, "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
    )
    return result.stdout.strip()


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "--initial-branch=dev")
    _git(repo, "config", "user.name", ACTIVE.name)
    _git(repo, "config", "user.email", ACTIVE.email)
    (repo / "file.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "file.txt")
    _git(repo, "commit", "-m", "chore: base")
    return repo


def test_repository_policy_loads_canonical_and_historical_identities() -> None:
    policy = load_policy(POLICY_PATH)

    assert policy.policy_id == "git-authorship-v1"
    assert policy.enforcement_start_commit == "cdb85b968a33b303d569a978c65c6e6e44b2080e"
    assert ACTIVE in policy.active_identities
    assert HISTORICAL in {item.identity for item in policy.historical_identities}
    assert GITHUB_COMMITTER in policy.service_committers


def test_regular_commit_requires_active_human_identity_after_enforcement() -> None:
    policy = load_policy(POLICY_PATH)

    assert audit_commit(policy, _commit(), historical=False).status == "PASS"

    audit = audit_commit(
        policy,
        _commit(author=HISTORICAL, committer=HISTORICAL),
        historical=False,
    )
    assert audit.status == "FAIL"
    assert {finding.code for finding in audit.findings} == {
        "INVALID_AUTHOR",
        "INVALID_COMMITTER",
    }


def test_historical_identity_is_accepted_only_for_historical_commit() -> None:
    policy = load_policy(POLICY_PATH)
    audit = audit_commit(
        policy,
        _commit(author=HISTORICAL, committer=HISTORICAL),
        historical=True,
    )

    assert audit.status == "PASS"


def test_github_service_identity_is_accepted_only_for_governed_merge() -> None:
    policy = load_policy(POLICY_PATH)
    valid = _commit(
        author=GITHUB_AUTHOR,
        committer=GITHUB_COMMITTER,
        parents=("a" * 40, "b" * 40),
        subject="Merge pull request: integrar cambio",
        message="Merge pull request: integrar cambio",
    )
    assert audit_commit(policy, valid, historical=False).status == "PASS"

    invalid = _commit(author=GITHUB_AUTHOR, committer=GITHUB_COMMITTER)
    audit = audit_commit(policy, invalid, historical=False)
    assert audit.status == "FAIL"
    assert "INVALID_AUTHOR" in {finding.code for finding in audit.findings}
    assert "INVALID_COMMITTER" in {finding.code for finding in audit.findings}


def test_v050_release_publication_merge_subject_is_accepted_by_governance_policy() -> None:
    policy = load_policy(POLICY_PATH)
    release_merge = _commit(
        author=GITHUB_AUTHOR,
        committer=GITHUB_COMMITTER,
        parents=("a" * 40, "b" * 40),
        subject="release: publicar MA/DVC v0.5.0",
        message="release: publicar MA/DVC v0.5.0",
    )

    assert audit_commit(policy, release_merge, historical=False).status == "PASS"


def test_release_merge_subject_is_accepted_by_governance_policy() -> None:
    policy = load_policy(POLICY_PATH)
    release_merge = _commit(
        author=GITHUB_AUTHOR,
        committer=GITHUB_COMMITTER,
        parents=("a" * 40, "b" * 40),
        subject="Merge release: v0.4.9 — informe oficial listo para publicación",
        message="Merge release: v0.4.9 — informe oficial listo para publicación",
    )

    assert audit_commit(policy, release_merge, historical=False).status == "PASS"


def test_assistant_and_invalid_coauthor_are_rejected() -> None:
    policy = load_policy(POLICY_PATH)
    assistant = _commit(
        author=Identity("OpenAI", "test@example.invalid"),
        committer=Identity("OpenAI", "test@example.invalid"),
    )
    audit = audit_commit(policy, assistant, historical=False)
    codes = {finding.code for finding in audit.findings}
    assert "DENIED_IDENTITY" in codes
    assert "INVALID_AUTHOR" in codes
    assert "INVALID_COMMITTER" in codes

    coauthored = _commit(message="feat: cambio\n\nCo-authored-by: OpenAI <bot@example.invalid>\n")
    coauthor_audit = audit_commit(policy, coauthored, historical=False)
    coauthor_codes = {finding.code for finding in coauthor_audit.findings}
    assert "DENIED_COAUTHOR" in coauthor_codes
    assert "INVALID_COAUTHOR" in coauthor_codes


def test_malformed_coauthor_trailer_is_rejected() -> None:
    policy = load_policy(POLICY_PATH)
    audit = audit_commit(
        policy,
        _commit(message="feat: cambio\n\nCo-authored-by: nombre sin correo\n"),
        historical=False,
    )

    assert audit.status == "FAIL"
    assert "MALFORMED_COAUTHOR" in {finding.code for finding in audit.findings}


def test_local_identity_uses_effective_git_configuration(tmp_path: Path) -> None:
    policy = load_policy(POLICY_PATH)
    repo = _init_repo(tmp_path)

    assert check_local_identity(repo, policy) == ()

    _git(repo, "config", "user.email", "alvaro@example.com")
    findings = check_local_identity(repo, policy)
    assert {finding.code for finding in findings} == {"INVALID_LOCAL_IDENTITY"}


def test_range_audit_reports_commits_and_writes_json(tmp_path: Path) -> None:
    source_policy = load_policy(POLICY_PATH)
    repo = _init_repo(tmp_path)
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "file.txt").write_text("base\nchange\n", encoding="utf-8")
    _git(repo, "add", "file.txt")
    _git(repo, "commit", "-m", "feat: cambio válido")
    head = _git(repo, "rev-parse", "HEAD")

    policy = AuthorshipPolicy(
        schema_version=source_policy.schema_version,
        policy_id=source_policy.policy_id,
        enforcement_start_commit=base,
        release_base_tag=source_policy.release_base_tag,
        active_identities=source_policy.active_identities,
        historical_identities=source_policy.historical_identities,
        merge_authors=source_policy.merge_authors,
        service_committers=source_policy.service_committers,
        allowed_coauthors=source_policy.allowed_coauthors,
        merge_commits=source_policy.merge_commits,
        denylist=source_policy.denylist,
    )

    report = audit_range(repo, policy, base=base, head=head, mode="pr")
    assert report.status == "PASS"
    assert report.commits_total == 1
    assert report.authors == (ACTIVE.display,)
    assert report.committers == (ACTIVE.display,)

    output = tmp_path / "report.json"
    write_report(report, output)
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["status"] == "PASS"
    assert payload["commits"][0]["sha"] == head


def test_invalid_policy_rejects_non_commit_enforcement_sha(tmp_path: Path) -> None:
    invalid = tmp_path / "authorship.toml"
    text = POLICY_PATH.read_text(encoding="utf-8").replace(
        'enforcement_start_commit = "cdb85b968a33b303d569a978c65c6e6e44b2080e"',
        'enforcement_start_commit = "dev"',
    )
    invalid.write_text(text, encoding="utf-8")

    with pytest.raises(ValueError, match="SHA-1 completo"):
        load_policy(invalid)
