"""Descubrimiento y selección explícita de perfiles contractuales."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..domain.contract import ContractConfig, ContractStatus
from ..domain.errors import ConfigurationError, UserInputError
from ..infrastructure.paths import find_project_root
from ..infrastructure.project_config import load_contract_config
from .project_configuration import DEFAULT_CONTRACT_PATH


@dataclass(frozen=True, slots=True)
class ContractProfile:
    """Metadatos mínimos de un perfil contractual disponible."""

    contract_id: str
    name: str
    status: ContractStatus
    supply_start: str
    supply_end: str
    path: Path

    def to_dict(self, *, root: Path | None = None) -> dict[str, str]:
        display_path = (
            self.path.resolve().relative_to(root.resolve()).as_posix()
            if root is not None
            else self.path.resolve().as_posix()
        )
        return {
            "contract_id": self.contract_id,
            "name": self.name,
            "status": self.status.value,
            "supply_start": self.supply_start,
            "supply_end": self.supply_end,
            "path": display_path,
        }


class ContractCatalog:
    """Catálogo de contratos TOML instalados en el repositorio."""

    def __init__(self, repo_root: Path, profiles: tuple[ContractProfile, ...]) -> None:
        self.repo_root = repo_root.resolve()
        self.profiles = profiles

    @classmethod
    def discover(cls, start: Path | None = None) -> ContractCatalog:
        repo_root = find_project_root(start or Path.cwd())
        contracts_dir = repo_root / "config" / "contracts"
        if not contracts_dir.is_dir():
            raise ConfigurationError(f"No existe el directorio de contratos: {contracts_dir}.")

        profiles: list[ContractProfile] = []
        seen_ids: set[str] = set()
        for path in sorted(contracts_dir.glob("*.toml")):
            contract = load_contract_config(path)
            if contract.contract_id in seen_ids:
                raise ConfigurationError(f"El contract_id {contract.contract_id!r} está duplicado.")
            seen_ids.add(contract.contract_id)
            profiles.append(_profile_from_contract(path, contract))

        if not profiles:
            raise ConfigurationError(
                f"No se encontraron perfiles contractuales en {contracts_dir}."
            )
        return cls(repo_root, tuple(profiles))

    def resolve(self, selector: str | Path | None = None) -> Path:
        """Resuelve un contract_id, nombre de archivo o ruta TOML."""

        if selector is None or str(selector).strip() == "":
            default_path = (self.repo_root / DEFAULT_CONTRACT_PATH).resolve()
            if not default_path.is_file():
                raise ConfigurationError(f"No existe el contrato por defecto: {default_path}.")
            return default_path

        text = str(selector).strip()
        candidate = Path(text)
        if candidate.suffix.lower() == ".toml" or any(
            separator in text for separator in ("/", "\\")
        ):
            if candidate.is_absolute():
                resolved = candidate.resolve()
            elif candidate.suffix.lower() == ".toml" and candidate.parent == Path("."):
                resolved = (self.repo_root / "config" / "contracts" / candidate).resolve()
            else:
                resolved = (self.repo_root / candidate).resolve()
            if not resolved.is_file():
                raise UserInputError(f"No existe el perfil contractual: {resolved}.")
            return resolved

        normalized = text.casefold()
        matches = [
            profile
            for profile in self.profiles
            if profile.contract_id.casefold() == normalized
            or profile.path.stem.casefold() == normalized
        ]
        if len(matches) == 1:
            return matches[0].path.resolve()
        if len(matches) > 1:
            raise UserInputError(
                f"El selector contractual {text!r} es ambiguo: "
                f"{[item.contract_id for item in matches]}."
            )
        available = ", ".join(profile.contract_id for profile in self.profiles)
        raise UserInputError(f"Contrato no encontrado: {text!r}. Disponibles: {available}.")

    def profile(self, selector: str | Path | None = None) -> ContractProfile:
        resolved = self.resolve(selector)
        for profile in self.profiles:
            if profile.path.resolve() == resolved:
                return profile
        return _profile_from_contract(resolved, load_contract_config(resolved))


def _profile_from_contract(path: Path, contract: ContractConfig) -> ContractProfile:
    return ContractProfile(
        contract_id=contract.contract_id,
        name=contract.name,
        status=contract.status,
        supply_start=contract.supply_start.isoformat(),
        supply_end=contract.supply_end.isoformat(),
        path=path.resolve(),
    )


__all__ = ["ContractCatalog", "ContractProfile"]
