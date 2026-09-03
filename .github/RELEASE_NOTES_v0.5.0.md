# MA/DVC v0.5.0

Release profesional del motor auditable para MA y DVC de la Licitación de Suministro 2025/02.

## Principales incorporaciones

- GUI Flet Material Design 3 y CLI Typer/Rich sobre una `AppFacade` común.
- Ejecución mensual y multiperíodo con checkpoints y reanudación.
- Catálogo de corridas y aliases `latest`, `current` y `published`.
- DVC contractual por distribuidora, código CNE y suministrador.
- Hojas MA quinceminutales Z2/Z3 y gráficos integrados al informe oficial.
- Lifecycle inmutable: cálculo, validación económica, performance, elegibilidad, publicación y package.
- Workspace Windows externo, UTF-8 estricto, progreso y logs incrementales.
- Distribución Windows x64 portable con Microsoft Defender, checksums, SBOM y provenance; Authenticode opcional cuando existen credenciales institucionales.

## Validación de release

- baseline económico `2026S1`: PASS;
- julio 2026 GUI/CLI: paridad PASS, delta DVC `0E-10 US$`;
- rango enero–julio y reanudación sin corridas nuevas: PASS;
- finalización mensual y de rango idempotentes: PASS;
- UAT sanitizado, autoría y quality gates: PASS.

Consulte `README.md`, `docs/INICIO_RAPIDO.md`, `docs/GUIA_OPERADOR.md` y `docs/UAT_Y_RELEASE.md`.
