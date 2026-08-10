# ADR 0006 — Compatibilidad y deprecación

- **Estado:** implemented
- **Fecha:** 2026

## Contexto

Consumidores existentes pueden depender del layout v0.3, pero mantener aliases y scripts históricos dentro del producto nuevo degradaría el contrato canónico.

## Decisión

- el CLI productivo expone solo la metodología vigente;
- la compatibilidad v0.3 se genera con `ma-dvc export` desde una corrida validada;
- el export no recalcula;
- los scripts históricos se retiran del árbol productivo y se preservan en Git;
- un alias histórico se documenta en el manifest de exportación;
- toda deprecación debe tener alcance y criterio de retiro.

## Consecuencias

- núcleo y schemas sin ambigüedad;
- consumidores disponen de transición explícita;
- la historia permanece en tags y commits sin código duplicado en el producto;
- retirar el export requiere coordinación con consumidores.
