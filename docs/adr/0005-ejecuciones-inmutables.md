# ADR 0005 — Corridas inmutables y publicación explícita

- **Estado:** implemented
- **Fecha:** 2026

## Contexto

Sobrescribir `data/processed` y `reports` impide demostrar qué inputs, código y configuración produjeron un resultado.

## Decisión

Cada intento crea:

```text
runs/<contract>/<YYYYMM>/<run_id>/
```

La corrida captura inputs, configuración, código, entorno, intermedios, outputs, logs y validación. Al finalizar se sella con manifest y SHA-256.

Publicar es un caso de uso separado que crea una copia bajo `runs/_published`; no cambia la corrida fuente.

## Reglas

- nunca reabrir o sobrescribir una corrida sellada;
- resume/partial crean otra corrida y registran parent;
- rutas relativas y portables;
- hash de inputs/outputs;
- Git y dirty flag;
- `current.json` solo como puntero;
- publicaciones anteriores se conservan.

## Consecuencias

- auditoría y rollback claros;
- mayor uso de disco;
- necesidad de política de retención externa;
- el modo in-place queda solo para diagnóstico.
