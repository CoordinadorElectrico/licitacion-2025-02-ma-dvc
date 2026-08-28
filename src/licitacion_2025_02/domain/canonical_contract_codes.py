"""Normalización cerrada de códigos de contrato PNP para Licitación 2025/02.

Los valores recibidos desde Asignación DX se consideran datos fuente. La llave
productiva se reconstruye con contexto contractual confiable y sólo es aceptada
si pertenece exactamente a la whitelist de 24 códigos de esta licitación.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum

from .contract import ZoneId
from .contractual_dimensions import ContractualDimensionEntry

CANONICAL_TENDER = "2025/02"
CANONICAL_SUPPLIER_ID = "ENEL_GENERACION"
CANONICAL_SUPPLIER = "Enel Generacion Chile S.A."
POLICY_ID = "codigo_contrato_licitacion_2025_02@1.0.0"

DISTRIBUTORS_BY_ZONE: dict[ZoneId, tuple[str, ...]] = {
    ZoneId.Z2: ("CGE DISTRIBUCION", "CONAFE", "EMELCA", "LITORAL"),
    ZoneId.Z3: (
        "CGE DISTRIBUCION",
        "LUZPARRAL",
        "LUZLINARES",
        "COPELEC",
        "FRONTEL",
        "COELCHA",
        "COOPELAN",
        "SOCOEPA",
    ),
}

CANONICAL_CONTRACT_CODE_LIST: tuple[str, ...] = (
    "2025/02_BS1Z2_BB_CGE DISTRIBUCION_Enel Generacion Chile S.A.",
    "2025/02_BS1Z2_BB_CONAFE_Enel Generacion Chile S.A.",
    "2025/02_BS1Z2_BB_EMELCA_Enel Generacion Chile S.A.",
    "2025/02_BS1Z2_BB_LITORAL_Enel Generacion Chile S.A.",
    "2025/02_BS1Z2_BV_CGE DISTRIBUCION_Enel Generacion Chile S.A.",
    "2025/02_BS1Z2_BV_CONAFE_Enel Generacion Chile S.A.",
    "2025/02_BS1Z2_BV_EMELCA_Enel Generacion Chile S.A.",
    "2025/02_BS1Z2_BV_LITORAL_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BB_CGE DISTRIBUCION_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BB_LUZPARRAL_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BB_LUZLINARES_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BB_COPELEC_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BB_FRONTEL_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BB_COELCHA_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BB_COOPELAN_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BB_SOCOEPA_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BV_CGE DISTRIBUCION_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BV_LUZPARRAL_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BV_LUZLINARES_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BV_COPELEC_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BV_FRONTEL_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BV_COELCHA_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BV_COOPELAN_Enel Generacion Chile S.A.",
    "2025/02_BS1Z3_BV_SOCOEPA_Enel Generacion Chile S.A.",
)
CANONICAL_CONTRACT_CODES: frozenset[str] = frozenset(CANONICAL_CONTRACT_CODE_LIST)


class CanonicalCodeStatus(StrEnum):
    """Resultado de normalizar una identidad contractual fuente."""

    UNCHANGED = "UNCHANGED"
    NORMALIZED = "NORMALIZED"
    REQUIRES_REVIEW = "REQUIRES_REVIEW"


@dataclass(frozen=True, slots=True)
class CanonicalCodeResolution:
    """Resolución trazable de código y suministrador."""

    source_code: str
    source_supplier: str
    canonical_code: str | None
    canonical_supplier: str | None
    canonical_supplier_id: str | None
    zone: str | None
    component: str | None
    distributor: str | None
    status: CanonicalCodeStatus
    reasons: tuple[str, ...]

    @property
    def accepted(self) -> bool:
        return self.status != CanonicalCodeStatus.REQUIRES_REVIEW

    def to_dict(self) -> dict[str, object]:
        return {
            "codigo_origen": self.source_code,
            "suministrador_origen": self.source_supplier,
            "codigo_normalizado": self.canonical_code or "",
            "suministrador_normalizado": self.canonical_supplier or "",
            "suministrador_id": self.canonical_supplier_id or "",
            "zona": self.zone or "",
            "componente": self.component or "",
            "distribuidora": self.distributor or "",
            "estado": self.status.value,
            "motivos": list(self.reasons),
        }


def comparable_text(value: object) -> str:
    """Normaliza acentos, espacios y caja para comparación, no para salida."""

    decomposed = unicodedata.normalize("NFKD", str(value or ""))
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    normalized = re.sub(r"\s+", " ", without_marks).strip().upper()
    return normalized


def compact_text(value: object) -> str:
    """Versión alfanumérica estable para aliases y tokens."""

    return re.sub(r"[^A-Z0-9]+", "", comparable_text(value))


def refers_to_tender_2025_02(value: object) -> bool:
    """Reconoce variantes inequívocas de la Licitación 2025/02."""

    text = comparable_text(value)
    compact = compact_text(value)
    if "LICITACION" in text or re.search(r"\bLIC\b", text):
        return bool(re.search(r"2025\D*0?2\b", text))
    return bool(re.search(r"2025\D*0?2\b", text)) or "202502" in compact


def _component_from_source(source_code: str) -> tuple[str | None, tuple[str, ...]]:
    text = comparable_text(source_code)
    padded = f" {re.sub(r'[_/\\-]+', ' ', text)} "
    base = bool(
        re.search(r"(?:^|[_\s])BB(?:$|[_\s])", text)
        or re.search(r"\b(?:BLOQUE|COMPONENTE)?\s*BASE\b", padded)
    )
    variable = bool(
        re.search(r"(?:^|[_\s])BV(?:$|[_\s])", text)
        or re.search(r"\b(?:BLOQUE|COMPONENTE)?\s*VARIABLE\b", padded)
    )
    if base and variable:
        return None, ("tipo_bloque_ambiguo",)
    if base:
        return "BB", ()
    if variable:
        return "BV", ()
    return None, ("tipo_bloque_no_determinado",)


def _supplier_is_enel(source_supplier: str, source_code: str) -> bool:
    source = compact_text(source_supplier)
    code = compact_text(source_code)
    if not source:
        return True
    aliases = {
        "ENEL",
        "ENELGENERACION",
        "ENELGENERACIONCHILE",
        "ENELGENERACIONCHILESA",
        "ENELGENERACIONSA",
    }
    return (
        source in aliases
        or source.startswith("ENELGENERACIONCHILE")
        or ("ENELGENERACIONCHILE" in code and source.startswith("ENEL"))
    )


def _distributor_from_context(entry: ContractualDimensionEntry) -> str | None:
    context = comparable_text(
        " ".join(
            (
                entry.nombre_corto,
                entry.grupo_balance_id,
                entry.grupo_balance_esperado,
                entry.distribuidora_id,
                entry.concesionaria_id,
                entry.concesionaria_nombre,
            )
        )
    )
    compact = compact_text(context)
    aliases: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("CONAFE", ("CONAFE",)),
        ("EMELCA", ("EMELCA", "EMPRESAELECTRICADECASABLANCA")),
        ("LITORAL", ("LITORAL", "COMPANIAELECTRICADELLITORAL")),
        ("LUZPARRAL", ("LUZPARRAL",)),
        ("LUZLINARES", ("LUZLINARES",)),
        ("COPELEC", ("COPELEC",)),
        ("FRONTEL", ("FRONTEL",)),
        ("COELCHA", ("COELCHA",)),
        ("COOPELAN", ("COOPELAN",)),
        ("SOCOEPA", ("SOCOEPA",)),
        ("CGE DISTRIBUCION", ("EMELECTRIC", "EMETAL", "CGED", "CGE")),
    )
    for canonical, markers in aliases:
        if any(marker in compact for marker in markers):
            return canonical
    return None


def _source_distributor_candidates(source_code: str) -> set[str]:
    compact = compact_text(source_code)
    candidates: set[str] = set()
    markers: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("CONAFE", ("CONAFE",)),
        ("EMELCA", ("EMELCA", "EMPRESAELECTRICADECASABLANCA")),
        ("LITORAL", ("LITORAL", "COMPANIAELECTRICADELLITORAL")),
        ("LUZPARRAL", ("LUZPARRAL",)),
        ("LUZLINARES", ("LUZLINARES",)),
        ("COPELEC", ("COPELEC",)),
        ("FRONTEL", ("FRONTEL",)),
        ("COELCHA", ("COELCHA",)),
        ("COOPELAN", ("COOPELAN",)),
        ("SOCOEPA", ("SOCOEPA",)),
        ("CGE DISTRIBUCION", ("EMELECTRIC", "EMETAL", "CGEDISTRIBUCION", "CGE")),
    )
    for canonical, aliases in markers:
        if any(alias in compact for alias in aliases):
            candidates.add(canonical)
    return candidates


def normalize_contract_code(
    *,
    source_code: object,
    source_supplier: object,
    entry: ContractualDimensionEntry,
) -> CanonicalCodeResolution:
    """Reconstruye y valida la llave canónica con contexto contractual confiable."""

    raw_code = re.sub(r"\s+", " ", str(source_code or "")).strip()
    raw_supplier = re.sub(r"\s+", " ", str(source_supplier or "")).strip()
    reasons: list[str] = []

    if not refers_to_tender_2025_02(raw_code):
        return CanonicalCodeResolution(
            source_code=raw_code,
            source_supplier=raw_supplier,
            canonical_code=None,
            canonical_supplier=None,
            canonical_supplier_id=None,
            zone=None,
            component=None,
            distributor=None,
            status=CanonicalCodeStatus.REQUIRES_REVIEW,
            reasons=("licitacion_no_identificada_como_2025_02",),
        )

    zone = entry.zona
    distributor = _distributor_from_context(entry)
    if distributor is None:
        reasons.append("distribuidora_no_determinada_desde_contexto_contractual")
    elif distributor not in DISTRIBUTORS_BY_ZONE[zone]:
        reasons.append("distribuidora_no_autorizada_para_zona")

    source_distributors = _source_distributor_candidates(raw_code)
    if distributor and source_distributors and distributor not in source_distributors:
        reasons.append("distribuidora_fuente_incompatible_con_contexto_contractual")

    component, component_issues = _component_from_source(raw_code)
    reasons.extend(component_issues)

    if not _supplier_is_enel(raw_supplier, raw_code):
        reasons.append("suministrador_explicito_distinto_de_enel")

    if reasons:
        blocking = {
            "distribuidora_no_determinada_desde_contexto_contractual",
            "distribuidora_no_autorizada_para_zona",
            "distribuidora_fuente_incompatible_con_contexto_contractual",
            "tipo_bloque_ambiguo",
            "tipo_bloque_no_determinado",
            "suministrador_explicito_distinto_de_enel",
        }
        if blocking.intersection(reasons):
            return CanonicalCodeResolution(
                source_code=raw_code,
                source_supplier=raw_supplier,
                canonical_code=None,
                canonical_supplier=None,
                canonical_supplier_id=None,
                zone=zone.value,
                component=component,
                distributor=distributor,
                status=CanonicalCodeStatus.REQUIRES_REVIEW,
                reasons=tuple(dict.fromkeys(reasons)),
            )

    if distributor is None or component is None:
        raise RuntimeError(
            "Invariante interna rota después de validar código contractual canónico."
        )
    canonical = f"{CANONICAL_TENDER}_BS1{zone.value}_{component}_{distributor}_{CANONICAL_SUPPLIER}"
    if canonical not in CANONICAL_CONTRACT_CODES:
        return CanonicalCodeResolution(
            source_code=raw_code,
            source_supplier=raw_supplier,
            canonical_code=None,
            canonical_supplier=None,
            canonical_supplier_id=None,
            zone=zone.value,
            component=component,
            distributor=distributor,
            status=CanonicalCodeStatus.REQUIRES_REVIEW,
            reasons=("codigo_reconstruido_fuera_de_whitelist",),
        )

    source_canonical = comparable_text(raw_code) == comparable_text(canonical)
    supplier_canonical = comparable_text(raw_supplier) in {
        "",
        comparable_text(CANONICAL_SUPPLIER),
    }
    status = (
        CanonicalCodeStatus.UNCHANGED
        if source_canonical and supplier_canonical and raw_code == canonical
        else CanonicalCodeStatus.NORMALIZED
    )
    normalized_reasons: list[str] = []
    if not source_canonical or raw_code != canonical:
        normalized_reasons.append("codigo_reconstruido_desde_componentes_canonicos")
    if not supplier_canonical or raw_supplier != CANONICAL_SUPPLIER:
        normalized_reasons.append("suministrador_homologado")
    if "EMELECTRIC" in compact_text(raw_code) or "EMETAL" in compact_text(raw_code):
        normalized_reasons.append("alias_historico_homologado_a_cge_distribucion")
    if re.search(r"BS[23]", compact_text(raw_code)):
        normalized_reasons.append("bloque_suministro_forzado_a_bs1")
    if re.search(r"BS1Z[23][ABC]", compact_text(raw_code)) or re.search(
        r"BS1[ABC]", compact_text(raw_code)
    ):
        normalized_reasons.append("segmento_horario_eliminado_del_codigo")

    return CanonicalCodeResolution(
        source_code=raw_code,
        source_supplier=raw_supplier,
        canonical_code=canonical,
        canonical_supplier=CANONICAL_SUPPLIER,
        canonical_supplier_id=CANONICAL_SUPPLIER_ID,
        zone=zone.value,
        component=component,
        distributor=distributor,
        status=status,
        reasons=tuple(dict.fromkeys(normalized_reasons)),
    )


__all__ = [
    "CANONICAL_CONTRACT_CODES",
    "CANONICAL_CONTRACT_CODE_LIST",
    "CANONICAL_SUPPLIER",
    "CANONICAL_SUPPLIER_ID",
    "CANONICAL_TENDER",
    "DISTRIBUTORS_BY_ZONE",
    "POLICY_ID",
    "CanonicalCodeResolution",
    "CanonicalCodeStatus",
    "compact_text",
    "comparable_text",
    "normalize_contract_code",
    "refers_to_tender_2025_02",
]
