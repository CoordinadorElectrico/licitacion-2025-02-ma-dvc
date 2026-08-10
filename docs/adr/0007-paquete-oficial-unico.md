# ADR 0007 — Paquete oficial único desde publicación vigente

- **Estado:** implemented
- **Fecha:** 2026-08-09
- **Responsable técnico:** Álvaro Arteaga

## Contexto

Los resultados podían encontrarse en carpetas mutables y existía la posibilidad de generar variantes por audiencia. Eso aumentaba el riesgo de distribuir artefactos distintos para un mismo cálculo, perder trazabilidad o empaquetar resultados no aprobados.

## Decisión

Se genera un único paquete mensual canónico:

```text
ma-dvc package <período> --contract <contract_id> --run <run_id>
```

Reglas:

- origen exclusivo en `runs/_published`;
- la publicación debe ser la vigente;
- no existe selector `--audience`;
- ZIP determinista y sidecar SHA-256;
- informe Excel values-only;
- resultados canónicos y parámetros efectivos;
- config/schemas del snapshot de cálculo;
- wheel, source archive, lockfile y SBOM;
- manifest de inputs sin incluir inputs brutos;
- rechazo de rutas personales, históricos y archivos inesperados.

El destinatario y canal se gestionan fuera del contenido técnico.

## Consecuencias

Positivas:

- un `run_id` y un SHA para todos los revisores;
- no hay divergencia por audiencia;
- replicabilidad y auditoría;
- separación entre cálculo, publicación y entrega;
- reducción de información sensible.

Costos:

- la publicación debe contener la política y schemas aplicables;
- requiere build reproducible y verificación ZIP;
- los inputs restringidos se entregan separadamente cuando exista autorización.

## Alternativas descartadas

### Paquetes `internal`, `cne`, `coordinados`, `replication`

Descartados por duplicación, riesgo de inconsistencia y complejidad operativa.

### Empaquetar desde `reports/`

Descartado porque es mutable y no garantiza una corrida validada.

### Incluir todos los inputs

Descartado por tamaño, confidencialidad y minimización de datos.
