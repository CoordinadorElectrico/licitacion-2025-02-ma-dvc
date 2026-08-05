# ADR 0004 — Esquemas canónicos de salida versionados

**Estado:** aceptada para implementación en `v0.4.0`
**Fecha:** 2026-08-05
**Responsable:** Álvaro Arteaga

---

## Contexto

Las salidas `v0.3.1` fueron evolucionando durante el desarrollo. Existen:

- aliases de columnas;
- nombres heredados;
- campos duplicados;
- unidades implícitas;
- campos de compatibilidad mezclados con campos canónicos;
- una columna `precio_contrato_usd_mwh` que en realidad representa `PCi`.

Esto dificulta la interpretación por terceros y hace riesgoso cambiar un archivo sin saber qué consumidores dependen de él.

## Decisión

Todos los artefactos productivos de `v0.4.0` tendrán un contrato canónico versionado.

Cada artefacto declarará:

```text
schema_id
schema_version
run_id
periodo
```

Los nombres serán `snake_case`, las unidades estarán en el nombre y las claves primarias serán explícitas.

Los esquemas iniciales objetivo son:

```text
ma_interval@2.0.0
withdrawal_interval@2.0.0
allocation_factor@1.0.0
assigned_withdrawal_interval@2.0.0
reference_factor@1.0.0
loss_factor_month@1.0.0
purchase_point_energy_interval@2.0.0
dvc_interval@2.0.0
dvc_hour@2.0.0
dvc_month@1.0.0
run_manifest@1.0.0
```

## Reglas de versionado

Se utilizará SemVer por esquema:

- major: cambio incompatible de semántica, nombre, tipo, unidad o clave;
- minor: campo opcional nuevo compatible;
- patch: corrección documental sin alterar validación.

## Compatibilidad

La salida canónica será la predeterminada.

Cuando exista una necesidad real, la aplicación podrá generar una exportación explícita:

```text
--schema v0.3
```

La compatibilidad será implementada en adaptadores de exportación, no mediante columnas duplicadas dentro del esquema canónico.

## Correcciones semánticas obligatorias

```text
precio_contrato_usd_mwh → pci_usd_mwh
```

Se agregará:

```text
precio_energia_indexado_usd_mwh
```

También se eliminarán duplicidades como:

```text
barra_pto_compra
Barra_Pto_Compra
```

## Consecuencias positivas

- interpretación inequívoca;
- validación automatizada;
- compatibilidad gobernada;
- documentación y código alineados;
- paquetes externos más profesionales.

## Consecuencias negativas

- cambios incompatibles respecto de CSV históricos;
- necesidad de adaptadores y migración;
- mayor disciplina de gobierno de schemas.

## Alternativas consideradas

### Mantener nombres históricos indefinidamente

Rechazada porque perpetúa errores semánticos.

### Cambiar nombres sin versionar

Rechazada porque rompería consumidores silenciosamente.

## Validación

La decisión se considerará implementada cuando:

- existan modelos tipados y schemas exportables;
- todos los artefactos productivos validen antes de escribirse;
- las pruebas cubran claves e invariantes;
- el contrato esté documentado en `docs/CONTRATO_DATOS.md`;
- el paquete de replicación incluya los schemas.
