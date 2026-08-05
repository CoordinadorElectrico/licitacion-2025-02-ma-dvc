# ADR 0003 — Política de insumos binarios y artefactos Excel

**Estado:** aceptada para implementación gradual en `v0.4.0`
**Fecha:** 2026-08-05
**Responsable:** Álvaro Arteaga

---

## Contexto

El repositorio contiene archivos binarios Excel de distinta naturaleza:

- plantilla MA, que forma parte del sistema;
- tablas oficiales de factores de referenciación;
- archivo anual de pérdidas zonales;
- otros insumos estructurales o periódicos.

Git no permite revisar diferencias internas de un binario y su crecimiento puede afectar el repositorio. Sin embargo, retirar estos archivos sin una política de procedencia e integridad disminuiría la reproducibilidad.

## Decisión

Se distinguirán tres categorías.

### A. Artefactos de software

Ejemplo:

```text
templates/ma/MA_Licitacion2025_02_template.xlsx
```

Podrán permanecer versionados cuando:

- sean parte estable del producto;
- no contengan datos operativos confidenciales;
- su tamaño sea razonable;
- tengan propósito de reporte o control;
- su hash se registre en cada corrida.

La plantilla no será motor productivo según ADR 0001.

### B. Insumos oficiales o de referencia

Ejemplos:

- tablas FR;
- pérdidas zonales;
- decretos o tablas de modulación;
- series de índices.

El estado objetivo será almacenarlos en un repositorio documental institucional controlado y referenciarlos mediante un manifest con:

```text
logical_name
version_or_effective_date
source_authority
source_document
retrieved_at
sha256
size_bytes
local_relative_path
```

Durante la transición podrán permanecer en Git. No se reescribirá el historial.

### C. Insumos operativos mensuales y resultados

No se versionarán en Git:

```text
data/raw/
data/staging/
data/processed/
inputs/monthly/
reports/
runs/
```

Se almacenarán en ubicaciones operativas o documentales definidas, con hashes registrados por la aplicación.

## Reglas

1. ningún binario se incorpora sin propietario, fuente, vigencia y propósito;
2. no se utilizarán nombres como `final`, `nuevo` o `último` sin versión o fecha;
3. una actualización de binario se commitea de forma aislada;
4. los PR deben explicar por qué cambió y qué períodos afecta;
5. los manifests deben registrar SHA-256;
6. no se incluirán entregables externos en el repositorio;
7. no se almacenarán credenciales ni datos personales innecesarios;
8. se evaluará Git LFS solo si existe una necesidad institucional, no como sustituto de la política documental.

## Consecuencias positivas

- separación entre producto y operación;
- mejor trazabilidad de fuentes;
- menor crecimiento del repositorio;
- paquetes de replicación verificables.

## Consecuencias negativas

- necesidad de acceso al repositorio documental;
- migración gradual de insumos existentes;
- mayor disciplina en manifests y vigencias.

## Alternativas consideradas

### Mantener todos los binarios en Git

Rechazada como política permanente por baja revisabilidad y crecimiento histórico.

### Eliminar todos los binarios inmediatamente

Rechazada porque rompería reproducibilidad y mezclaría una migración de datos con la refactorización.

## Plan de transición

1. mantener template y binarios actuales en `v0.3.1`;
2. registrar hashes en golden baseline;
3. definir manifest de insumos en Fase 4;
4. migrar insumos oficiales a ubicación controlada;
5. conservar adaptadores para rutas locales configurables;
6. documentar la política de retención antes de `v0.4.0`.
