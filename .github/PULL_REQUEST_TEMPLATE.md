## Objetivo

<!-- Problema concreto y resultado esperado. -->

## Alcance

<!-- Componentes, contratos, períodos y artefactos afectados. -->

## Fuentes y decisión

<!-- Bases, configuración, ADR o antecedente que sustenta el cambio. -->

## Impacto

- [ ] No modifica metodología ni resultado económico.
- [ ] Modifica metodología y cuenta con revisión/ADR.
- [ ] Modifica schemas/versionado.
- [ ] Modifica inputs o referencias.
- [ ] Modifica publicación, paquete o seguridad.
- [ ] Modifica documentación únicamente.

## Validación

```text
Ruff:
Mypy Windows/Linux:
Tests:
Cobertura:
Golden/paridad:
Rendimiento:
Build/install:
Docs check:
Autoría:
```

## Evidencia

<!-- run_id, hashes, paths externos autorizados o resultados resumidos. No adjunte datos restringidos. -->

## Riesgos y rollback

<!-- Fallos posibles, compatibilidad, supercesión y forma de reversión. -->

## Checklist

- [ ] Working tree limpio antes de la aceptación.
- [ ] No se agregaron inputs mensuales, runs, packages o secretos.
- [ ] Parámetros críticos permanecen en configuración.
- [ ] Tests cubren la regresión.
- [ ] Documentación afectada está actualizada.
- [ ] Schemas fueron regenerados cuando corresponde.
- [ ] `CI · gate` corresponde al último SHA y está verde.
- [ ] Author, committer y trailers cumplen `config/governance/authorship.toml`.
- [ ] Revisión CODEOWNERS completada.
