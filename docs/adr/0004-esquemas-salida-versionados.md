# ADR 0004 — Artefactos canónicos versionados

- **Estado:** implemented
- **Fecha:** 2026

## Contexto

Los CSV históricos contenían nombres ambiguos, unidades implícitas y aliases. Cambios silenciosos dificultaban consumidores y auditoría.

## Decisión

Cada artefacto canónico declara `artifact_type` y `schema_version`. Los schemas JSON se generan desde modelos tipados.

Artefactos productivos:

```text
ma_interval@2.0.0
assigned_withdrawal_interval@2.0.0
purchase_point_energy_interval@2.0.0
dvc_interval@2.0.0
dvc_hour@2.0.0
```

## Reglas

- encabezado exacto;
- `snake_case`;
- unidad en el nombre de campo;
- clave primaria explícita;
- timestamps auxiliares;
- no duplicar semántica;
- evolución SemVer;
- compatibilidad v0.3 mediante exportador separado.

## Consecuencias

- consumidores validan antes de leer;
- cambios incompatibles requieren nueva versión;
- el layout anterior no contamina el modelo nuevo;
- modelos y schemas deben permanecer sincronizados en CI.
