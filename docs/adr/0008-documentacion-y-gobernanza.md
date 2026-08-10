# ADR 0008 — Documentación consolidada y gobernada

- **Estado:** implemented
- **Fecha:** 2026-08-09
- **Responsable técnico:** Álvaro Arteaga

## Contexto

La evolución incremental produjo más de cinco mil líneas documentales con repeticiones, referencias a fases cerradas, guías superpuestas y estados obsoletos. Para una entrega a terceros, esa estructura podía confundir sobre la fuente vigente.

## Decisión

La documentación pública del producto se organiza alrededor de:

```text
README.md
GUIA_OPERADOR
ESPECIFICACION_METODOLOGICA
CONTRATO_DATOS
ARQUITECTURA
VALIDACIONES_Y_CONTROLES
PUBLICACION_RESULTADOS
REPLICABILIDAD_EXTERNA
GOBERNANZA
ROADMAP_V0.4.0
ADR
CHANGELOG / SECURITY / CONTRIBUTING / NOTICE
```

Reglas:

- cada materia tiene un documento principal;
- README es breve y sirve como portal;
- no se mantienen diarios de fase;
- fórmulas y parámetros no se duplican en múltiples manuales;
- documentos obsoletos se eliminan, no se dejan como stubs;
- enlaces relativos se verifican automáticamente;
- se prohíben rutas personales y placeholders no autorizados;
- la gobernanza documental se ejecuta en pre-commit y CI.

## Consecuencias

- menor volumen y menor contradicción;
- manual de operador claramente separado de especificación;
- release y replicabilidad auditables;
- cambios documentales bloquean CI si rompen enlaces o requisitos;
- ADR conservan historia sin contaminar manuales vigentes.

## Alternativas descartadas

### Conservar todos los documentos antiguos

Descartado porque obliga a terceros a determinar cuál está vigente.

### Un único documento monolítico

Descartado porque mezcla audiencias y dificulta mantenimiento.

### Documentación sin validación automática

Descartado por riesgo de enlaces rotos y regresión editorial.
