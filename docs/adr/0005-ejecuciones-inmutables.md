# ADR 0005 — Ejecuciones inmutables y publicación explícita

**Estado:** aceptada para implementación en `v0.4.0`
**Fecha:** 2026-08-05
**Responsable:** Álvaro Arteaga

---

## Contexto

La operación actual escribe directamente en carpetas mensuales y puede sobrescribir resultados previos. Cuando un insumo se corrige, es necesario crear respaldos manuales para comparar antes y después.

Para una herramienta institucional, una corrida debe poder reconstruirse y auditarse sin depender de copias manuales ni de la memoria del operador.

## Decisión

Cada ejecución tendrá un `run_id` único y un directorio inmutable.

Estructura objetivo:

```text
runs/
└── YYYYMM/
    └── <run_id>/
        ├── inputs/
        ├── intermediate/
        ├── outputs/
        ├── logs/
        ├── validation/
        └── run_manifest.json
```

Formato recomendado de `run_id`:

```text
YYYYMM-YYYYMMDDTHHMMSSZ-<commit_corto>
```

Una nueva ejecución nunca modifica una corrida cerrada.

## Estados de corrida

```text
PLANNED
RUNNING
FAILED
COMPLETED
VALIDATED
PUBLISHED
SUPERSEDED
```

Transiciones principales:

```text
PLANNED → RUNNING
RUNNING → FAILED | COMPLETED
COMPLETED → VALIDATED
VALIDATED → PUBLISHED
PUBLISHED → SUPERSEDED
```

Solo una corrida `VALIDATED` puede publicarse.

## Publicación

La publicación es una acción explícita:

```text
ma-dvc publish <periodo> --run <run_id>
```

La aplicación podrá mantener un puntero o índice a la corrida publicada, sin copiar ni alterar su contenido.

## Manifest

El manifest registrará:

- versión de aplicación;
- commit y estado dirty;
- configuración efectiva;
- hashes de insumos;
- schemas;
- métricas;
- controles;
- errores y advertencias;
- tiempos;
- operador y entorno;
- hashes de salidas.

## Reejecución parcial

`--from` o `--resume` podrán reutilizar artefactos únicamente cuando:

- pertenecen a la misma corrida o a una dependencia explícitamente referenciada;
- su hash coincide;
- su schema es compatible;
- el manifest registra la reutilización.

No se copiarán resultados entre carpetas sin lineage.

## Consecuencias positivas

- auditoría completa;
- comparación natural entre correcciones;
- ausencia de sobrescritura silenciosa;
- publicación reproducible;
- mejor diagnóstico de errores.

## Consecuencias negativas

- mayor uso de almacenamiento;
- necesidad de política de retención;
- mayor complejidad de orquestación.

## Alternativas consideradas

### Sobrescribir y mantener backups manuales

Rechazada por fragilidad y falta de trazabilidad.

### Versionar resultados en Git

Rechazada por tamaño, confidencialidad y mezcla de ciclos de vida.

## Retención

La política institucional de retención se definirá antes del release. Como mínimo, las corridas publicadas y sus manifests no podrán eliminarse por una limpieza automática.
