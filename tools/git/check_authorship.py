"""Aplica la política de autoría humana y contribuciones asistidas del repositorio."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

DEFAULT_POLICY = Path("config/governance/authorship.toml")
COAUTHOR_PREFIX_RE = re.compile(r"(?im)^Co-authored-by\s*:")
COAUTHOR_RE = re.compile(
    r"(?im)^Co-authored-by\s*:\s*(?P<name>[^<>\r\n]+?)\s*<(?P<email>[^<>\s]+)>\s*$"
)
type AuditMode = Literal["local", "pr", "release"]


@dataclass(frozen=True, slots=True)
class Identity:
    name: str
    email: str

    @property
    def display(self) -> str:
        return f"{self.name} <{self.email}>"

    @property
    def key(self) -> tuple[str, str]:
        return (self.name, self.email.casefold())


@dataclass(frozen=True, slots=True)
class HistoricalIdentity:
    identity: Identity
    reason: str


@dataclass(frozen=True, slots=True)
class MergePolicy:
    minimum_parents: int
    subject_prefixes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Denylist:
    names: frozenset[str]
    emails: frozenset[str]
    email_domains: frozenset[str]


@dataclass(frozen=True, slots=True)
class AuthorshipPolicy:
    schema_version: int
    policy_id: str
    enforcement_start_commit: str
    release_base_tag: str
    active_identities: tuple[Identity, ...]
    historical_identities: tuple[HistoricalIdentity, ...]
    merge_authors: tuple[Identity, ...]
    service_committers: tuple[Identity, ...]
    allowed_coauthors: tuple[Identity, ...]
    merge_commits: MergePolicy
    denylist: Denylist


@dataclass(frozen=True, slots=True)
class CommitRecord:
    sha: str
    parents: tuple[str, ...]
    author: Identity
    committer: Identity
    subject: str
    message: str

    @property
    def is_merge(self) -> bool:
        return len(self.parents) >= 2


@dataclass(frozen=True, slots=True)
class Finding:
    commit: str | None
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class CommitAudit:
    sha: str
    subject: str
    author: str
    committer: str
    parents: int
    historical: bool
    status: Literal["PASS", "FAIL"]
    findings: tuple[Finding, ...]


@dataclass(frozen=True, slots=True)
class AuditReport:
    schema_version: str
    policy_id: str
    mode: AuditMode
    base: str
    head: str
    enforcement_start_commit: str
    generated_at_utc: str
    status: Literal["PASS", "FAIL"]
    commits_total: int
    findings_total: int
    authors: tuple[str, ...]
    committers: tuple[str, ...]
    commits: tuple[CommitAudit, ...]
    findings: tuple[Finding, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _identity(raw: object, *, field: str) -> Identity:
    if not isinstance(raw, dict):
        raise ValueError(f"{field} debe ser una tabla TOML.")
    name = raw.get("name")
    email = raw.get("email")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"{field}.name es obligatorio.")
    if not isinstance(email, str) or "@" not in email:
        raise ValueError(f"{field}.email no es válido.")
    return Identity(name=name.strip(), email=email.strip())


def _identity_list(raw: object, *, field: str) -> tuple[Identity, ...]:
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{field} debe contener al menos una identidad.")
    identities = tuple(_identity(item, field=f"{field}[]") for item in raw)
    if len({identity.key for identity in identities}) != len(identities):
        raise ValueError(f"{field} contiene identidades duplicadas.")
    return identities


def _string_tuple(raw: object, *, field: str) -> tuple[str, ...]:
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{field} debe ser una lista TOML no vacía.")
    if not all(isinstance(item, str) and item.strip() for item in raw):
        raise ValueError(f"{field} contiene valores inválidos.")
    return tuple(cast(str, item).strip() for item in raw)


def load_policy(path: Path) -> AuthorshipPolicy:
    """Carga y valida la política de autoría versionada."""

    with path.open("rb") as file:
        raw = tomllib.load(file)

    historical_raw = raw.get("historical_identities")
    if not isinstance(historical_raw, list) or not historical_raw:
        raise ValueError("historical_identities debe contener al menos una identidad.")
    historical: list[HistoricalIdentity] = []
    for item in historical_raw:
        identity = _identity(item, field="historical_identities[]")
        reason = item.get("reason") if isinstance(item, dict) else None
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("Cada historical_identities[] requiere reason.")
        historical.append(HistoricalIdentity(identity=identity, reason=reason.strip()))

    merge_raw = raw.get("merge_commits")
    if not isinstance(merge_raw, dict):
        raise ValueError("merge_commits debe ser una tabla TOML.")
    minimum_parents = merge_raw.get("minimum_parents")
    if not isinstance(minimum_parents, int) or minimum_parents < 2:
        raise ValueError("merge_commits.minimum_parents debe ser >= 2.")

    deny_raw = raw.get("denylist")
    if not isinstance(deny_raw, dict):
        raise ValueError("denylist debe ser una tabla TOML.")

    policy = AuthorshipPolicy(
        schema_version=int(raw.get("schema_version", 0)),
        policy_id=str(raw.get("policy_id", "")).strip(),
        enforcement_start_commit=str(raw.get("enforcement_start_commit", "")).strip(),
        release_base_tag=str(raw.get("release_base_tag", "")).strip(),
        active_identities=_identity_list(raw.get("active_identities"), field="active_identities"),
        historical_identities=tuple(historical),
        merge_authors=_identity_list(raw.get("merge_authors"), field="merge_authors"),
        service_committers=_identity_list(
            raw.get("service_committers"), field="service_committers"
        ),
        allowed_coauthors=_identity_list(raw.get("allowed_coauthors"), field="allowed_coauthors"),
        merge_commits=MergePolicy(
            minimum_parents=minimum_parents,
            subject_prefixes=_string_tuple(
                merge_raw.get("subject_prefixes"), field="merge_commits.subject_prefixes"
            ),
        ),
        denylist=Denylist(
            names=frozenset(
                value.casefold()
                for value in _string_tuple(deny_raw.get("name_exact"), field="denylist.name_exact")
            ),
            emails=frozenset(
                value.casefold()
                for value in _string_tuple(
                    deny_raw.get("email_exact"), field="denylist.email_exact"
                )
            ),
            email_domains=frozenset(
                value.casefold()
                for value in _string_tuple(
                    deny_raw.get("email_domains"), field="denylist.email_domains"
                )
            ),
        ),
    )
    if policy.schema_version != 1:
        raise ValueError(f"schema_version no soportado: {policy.schema_version}.")
    if not policy.policy_id:
        raise ValueError("policy_id es obligatorio.")
    if not re.fullmatch(r"[0-9a-f]{40}", policy.enforcement_start_commit):
        raise ValueError("enforcement_start_commit debe ser un SHA-1 completo.")
    if not policy.release_base_tag:
        raise ValueError("release_base_tag es obligatorio.")
    return policy


def _run_git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    executable = shutil.which("git")
    if executable is None:
        raise RuntimeError("No se encontró git en PATH.")
    command = [executable, "-C", str(repo), *args]
    return subprocess.run(  # noqa: S603
        command,
        check=check,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
    )


def resolve_revision(repo: Path, revision: str) -> str:
    """Resuelve una revisión a un commit completo."""

    result = _run_git(repo, "rev-parse", "--verify", f"{revision}^{{commit}}")
    return result.stdout.strip()


def read_commit(repo: Path, revision: str) -> CommitRecord:
    """Lee identidad, padres y mensaje de un commit."""

    format_text = "%H%x00%P%x00%an%x00%ae%x00%cn%x00%ce%x00%s%x00%B"
    result = _run_git(repo, "show", "-s", f"--format={format_text}", revision)
    parts = result.stdout.split("\x00", 7)
    if len(parts) != 8:
        raise ValueError(f"No se pudo interpretar el commit {revision}.")
    sha, parents, author_name, author_email, committer_name, committer_email, subject, message = (
        part.strip() for part in parts
    )
    return CommitRecord(
        sha=sha,
        parents=tuple(parents.split()) if parents else (),
        author=Identity(author_name, author_email),
        committer=Identity(committer_name, committer_email),
        subject=subject,
        message=message,
    )


def list_commits(repo: Path, base: str, head: str) -> tuple[str, ...]:
    """Lista commits introducidos por el rango base..head en orden cronológico."""

    result = _run_git(repo, "rev-list", "--reverse", f"{base}..{head}")
    return tuple(line.strip() for line in result.stdout.splitlines() if line.strip())


def is_ancestor(repo: Path, ancestor: str, descendant: str) -> bool:
    """Indica si ancestor pertenece a la historia de descendant."""

    result = _run_git(repo, "merge-base", "--is-ancestor", ancestor, descendant, check=False)
    if result.returncode not in {0, 1}:
        raise ValueError(result.stderr.strip() or "git merge-base falló.")
    return result.returncode == 0


def _is_allowed(identity: Identity, allowed: tuple[Identity, ...]) -> bool:
    return identity.key in {item.key for item in allowed}


def _deny_reason(identity: Identity, denylist: Denylist) -> str | None:
    if identity.name.casefold() in denylist.names:
        return f"nombre denegado: {identity.name!r}"
    email = identity.email.casefold()
    if email in denylist.emails:
        return f"correo denegado: {identity.email!r}"
    domain = email.rsplit("@", 1)[-1] if "@" in email else ""
    if domain in denylist.email_domains:
        return f"dominio denegado: {domain!r}"
    return None


def _coauthors(message: str) -> tuple[tuple[Identity, ...], bool]:
    matches = tuple(
        Identity(match.group("name").strip(), match.group("email").strip())
        for match in COAUTHOR_RE.finditer(message)
    )
    prefixes = len(COAUTHOR_PREFIX_RE.findall(message))
    return matches, prefixes != len(matches)


def audit_commit(
    policy: AuthorshipPolicy,
    commit: CommitRecord,
    *,
    historical: bool,
) -> CommitAudit:
    """Evalúa un commit contra la política, sin acceder a Git."""

    findings: list[Finding] = []
    for role, identity in (("author", commit.author), ("committer", commit.committer)):
        reason = _deny_reason(identity, policy.denylist)
        if reason:
            findings.append(Finding(commit.sha, "DENIED_IDENTITY", f"{role}: {reason}."))

    if commit.is_merge:
        if len(commit.parents) < policy.merge_commits.minimum_parents:
            findings.append(
                Finding(commit.sha, "INVALID_MERGE", "El merge no tiene suficientes padres.")
            )
        if not any(
            commit.subject.startswith(prefix) for prefix in policy.merge_commits.subject_prefixes
        ):
            findings.append(
                Finding(
                    commit.sha,
                    "INVALID_MERGE_SUBJECT",
                    f"Asunto de merge no autorizado: {commit.subject!r}.",
                )
            )
        if not _is_allowed(commit.author, policy.merge_authors):
            findings.append(
                Finding(
                    commit.sha,
                    "INVALID_MERGE_AUTHOR",
                    f"Autor de merge no autorizado: {commit.author.display}.",
                )
            )
        if not _is_allowed(commit.committer, policy.service_committers):
            findings.append(
                Finding(
                    commit.sha,
                    "INVALID_SERVICE_COMMITTER",
                    f"Committer de servicio no autorizado: {commit.committer.display}.",
                )
            )
    else:
        regular_allowed = policy.active_identities
        if historical:
            regular_allowed = (
                *policy.active_identities,
                *(item.identity for item in policy.historical_identities),
            )
        if not _is_allowed(commit.author, regular_allowed):
            findings.append(
                Finding(
                    commit.sha,
                    "INVALID_AUTHOR",
                    f"Autor no autorizado: {commit.author.display}.",
                )
            )
        if not _is_allowed(commit.committer, regular_allowed):
            findings.append(
                Finding(
                    commit.sha,
                    "INVALID_COMMITTER",
                    f"Committer no autorizado: {commit.committer.display}.",
                )
            )

    coauthors, malformed = _coauthors(commit.message)
    if malformed:
        findings.append(
            Finding(
                commit.sha,
                "MALFORMED_COAUTHOR",
                "Existe un trailer Co-authored-by con formato inválido.",
            )
        )
    seen: set[tuple[str, str]] = set()
    for coauthor in coauthors:
        reason = _deny_reason(coauthor, policy.denylist)
        if reason:
            findings.append(Finding(commit.sha, "DENIED_COAUTHOR", f"Co-author: {reason}."))
        if not _is_allowed(coauthor, policy.allowed_coauthors):
            findings.append(
                Finding(
                    commit.sha,
                    "INVALID_COAUTHOR",
                    f"Co-author no autorizado: {coauthor.display}.",
                )
            )
        if coauthor.key in seen:
            findings.append(
                Finding(
                    commit.sha,
                    "DUPLICATE_COAUTHOR",
                    f"Co-author duplicado: {coauthor.display}.",
                )
            )
        seen.add(coauthor.key)

    return CommitAudit(
        sha=commit.sha,
        subject=commit.subject,
        author=commit.author.display,
        committer=commit.committer.display,
        parents=len(commit.parents),
        historical=historical,
        status="FAIL" if findings else "PASS",
        findings=tuple(findings),
    )


def audit_range(
    repo: Path,
    policy: AuthorshipPolicy,
    *,
    base: str,
    head: str,
    mode: AuditMode,
) -> AuditReport:
    """Audita todos los commits introducidos por base..head."""

    base_sha = resolve_revision(repo, base)
    head_sha = resolve_revision(repo, head)
    enforcement_sha = resolve_revision(repo, policy.enforcement_start_commit)
    commit_shas = list_commits(repo, base_sha, head_sha)
    audits: list[CommitAudit] = []
    for sha in commit_shas:
        historical = is_ancestor(repo, sha, enforcement_sha)
        audits.append(audit_commit(policy, read_commit(repo, sha), historical=historical))

    findings = tuple(finding for audit in audits for finding in audit.findings)
    return AuditReport(
        schema_version="1.0.0",
        policy_id=policy.policy_id,
        mode=mode,
        base=base_sha,
        head=head_sha,
        enforcement_start_commit=enforcement_sha,
        generated_at_utc=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        status="FAIL" if findings else "PASS",
        commits_total=len(audits),
        findings_total=len(findings),
        authors=tuple(sorted({audit.author for audit in audits})),
        committers=tuple(sorted({audit.committer for audit in audits})),
        commits=tuple(audits),
        findings=findings,
    )


def write_report(report: AuditReport, path: Path) -> None:
    """Escribe evidencia JSON legible y determinista salvo timestamp."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report.to_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def print_report(report: AuditReport) -> None:
    """Muestra un resumen accionable del resultado."""

    print(
        f"Autoría {report.status} · modo={report.mode} · commits={report.commits_total} "
        f"· política={report.policy_id}"
    )
    print(f"Rango: {report.base}..{report.head}")
    for finding in report.findings:
        commit = finding.commit[:12] if finding.commit else "LOCAL"
        print(f"[{finding.code}] {commit}: {finding.message}")


def check_local_identity(repo: Path, policy: AuthorshipPolicy) -> tuple[Finding, ...]:
    """Comprueba la identidad Git efectiva antes de crear un commit."""

    name = _run_git(repo, "config", "--get", "user.name", check=False).stdout.strip()
    email = _run_git(repo, "config", "--get", "user.email", check=False).stdout.strip()
    current = Identity(name=name, email=email)
    findings: list[Finding] = []
    if not name or not email:
        findings.append(
            Finding(None, "MISSING_LOCAL_IDENTITY", "user.name o user.email no está configurado.")
        )
    elif not _is_allowed(current, policy.active_identities):
        allowed = ", ".join(identity.display for identity in policy.active_identities)
        findings.append(
            Finding(
                None,
                "INVALID_LOCAL_IDENTITY",
                f"Identidad Git efectiva no autorizada: {current.display}. Permitida: {allowed}.",
            )
        )
    reason = _deny_reason(current, policy.denylist)
    if reason:
        findings.append(Finding(None, "DENIED_LOCAL_IDENTITY", reason))
    return tuple(findings)


def _policy_path(repo: Path, raw: str) -> Path:
    path = Path(raw)
    return path if path.is_absolute() else repo / path


def _command_check_local(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    policy = load_policy(_policy_path(repo, args.policy))
    findings = check_local_identity(repo, policy)
    if findings:
        for finding in findings:
            print(f"[{finding.code}] {finding.message}")
        print("Autoría local FAIL")
        return 1
    identity = policy.active_identities[0]
    print(f"Autoría local PASS · {identity.display}")
    return 0


def _command_audit_range(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    policy = load_policy(_policy_path(repo, args.policy))
    report = audit_range(
        repo,
        policy,
        base=args.base,
        head=args.head,
        mode=cast(AuditMode, args.mode),
    )
    if args.report:
        write_report(report, Path(args.report))
    print_report(report)
    return 0 if report.status == "PASS" else 1


def _command_audit_outgoing(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    policy = load_policy(_policy_path(repo, args.policy))
    base = _run_git(repo, "merge-base", args.base_ref, "HEAD").stdout.strip()
    report = audit_range(repo, policy, base=base, head="HEAD", mode="local")
    if args.report:
        write_report(report, Path(args.report))
    print_report(report)
    return 0 if report.status == "PASS" else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="Raíz del repositorio Git.")
    parser.add_argument(
        "--policy",
        default=str(DEFAULT_POLICY),
        help="Política TOML relativa al repositorio o ruta absoluta.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    local = subparsers.add_parser("check-local", help="Valida user.name y user.email efectivos.")
    local.set_defaults(handler=_command_check_local)

    audit = subparsers.add_parser("audit-range", help="Audita todos los commits base..head.")
    audit.add_argument("--base", required=True)
    audit.add_argument("--head", default="HEAD")
    audit.add_argument("--mode", choices=("pr", "release"), required=True)
    audit.add_argument("--report")
    audit.set_defaults(handler=_command_audit_range)

    outgoing = subparsers.add_parser(
        "audit-outgoing", help="Audita commits locales desde el merge-base con origin/dev."
    )
    outgoing.add_argument("--base-ref", default="origin/dev")
    outgoing.add_argument("--report")
    outgoing.set_defaults(handler=_command_audit_outgoing)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = cast(Any, args.handler)
    try:
        return int(handler(args))
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"Autoría ERROR · {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
