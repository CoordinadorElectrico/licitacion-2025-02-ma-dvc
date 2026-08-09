# Pruebas automatizadas y CI

## 1. Objetivo

La Fase 11 convierte las garantías funcionales, económicas, criptográficas y de rendimiento de
`v0.4.0` en una puerta de integración continua reproducible. El resultado obligatorio de cada
Pull Request es el check estable de aceptación:

```text
CI · gate
```

El gate solo aprueba cuando calidad estática, pruebas multiplataforma, cobertura, rendimiento
sintético, build y smoke install terminan correctamente.

## 2. Alcance de las suites

| Suite | Propósito | Ejecución obligatoria |
|---|---|---|
| `unit` | Reglas puras, servicios y fronteras aisladas | Linux y Windows |
| `integration` | Encadenamiento de componentes, artefactos, runs y calendarios | Linux y Windows |
| `golden` | Regresión gobernada enero-junio 2026 | Linux y Windows |
| `architecture` / `configuration` | Invariantes estructurales, configuración y schemas | Linux y Windows |
| `smoke` | CLI y entrypoints instalables | Linux y Windows |
| `performance` | Alarmas sintéticas de degradación severa | Linux |
| `excel_com` | Integración real con Excel instalado | Workflow manual y runner propio Windows |

Las pruebas `excel_com` no pertenecen al núcleo de cálculo ni bloquean los PR en runners hospedados.
Excel continúa siendo un control opcional e independiente.

## 3. Puertas de cobertura

La cobertura se mide con branches habilitados y se aplica mediante dos umbrales independientes:

```text
cobertura global >= 80 %
cobertura de src/licitacion_2025_02/domain >= 90 %
```

La puerta se implementa en:

```text
tools/ci/run_coverage_gate.py
tools/ci/check_coverage.py
```

Genera evidencia auditable en:

```text
_ci/coverage/coverage.json
_ci/coverage/coverage.xml
_ci/coverage/html/
_ci/coverage/gate.json
```

La cobertura global configurada en `coverage.py` es 80 %. El mínimo de dominio se calcula por
separado para evitar elevar artificialmente el umbral global o esconder una caída del núcleo
contractual detrás de pruebas de infraestructura.

## 4. Regresión 2026S1

La referencia aprobada se conserva en:

```text
tests/golden/2026S1/expected_totals.json
```

La suite valida:

- períodos enero-junio de 2026;
- precio indexado mensual recalculado desde contrato y CPI;
- perfiles de calendario, incluido abril con hora operacional 25;
- conciliación mensual y semestral de energía equivalente y DVC;
- hashes de insumos binarios versionados;
- estabilidad explícita de la deriva textual preexistente registrada.

Los insumos mensuales voluminosos y los outputs históricos completos no están versionados. Por
ello, el runner de GitHub no recalcula el DVC real de los seis meses desde raw. La prueba golden de
CI protege el baseline numérico, la configuración reproducible disponible y sus huellas; la
reproducción integral enero-junio con los insumos oficiales corresponde al protocolo de UAT y
release.

### Deriva textual detectada

`reference_state_drift.json` documenta cuatro diferencias previas a esta fase:

- una diferencia explicada exclusivamente por normalización CRLF a LF;
- tres diferencias de contenido que requieren revisión de gobernanza.

El baseline histórico no se modifica para ocultarlas. CI fija la huella histórica y la huella
actual observada, y falla ante cualquier cambio adicional no registrado.

## 5. Rendimiento sintético en CI

El presupuesto pequeño de CI se encuentra en:

```text
config/performance/ci_smoke.toml
```

Ejecuta tres rutas críticas existentes:

```text
retiros asignados por streaming
ruteo compilado a puntos de compra
valorización DVC rápida
```

Sus umbrales son deliberadamente amplios y solo detectan degradaciones de orden de magnitud. El
informe declara:

```text
authoritative = false
runner_comparability_required = false
formal_comparison_phase = 12
```

Un resultado PASS de GitHub Actions no demuestra que el rendimiento sea aceptable en el notebook
corporativo. La comparación formal `v0.3` versus `v0.4`, con igual máquina, iguales insumos y
corridas frías/calientes repetidas, se conserva como evidencia autoritativa fuera de CI.

La evidencia queda en:

```text
_ci/benchmarks/benchmark_report.json
_ci/benchmarks/<benchmark_id>.json
```

## 6. Workflows

### `.github/workflows/ci.yml`

Se ejecuta en Pull Requests y pushes a `dev` y `main`, además de permitir ejecución manual. Sus
jobs son:

```text
quality
  ruff check
  ruff format --check
  mypy estricto
  configuración contractual
  schemas de configuración, artefactos, runs/manifests y validación

tests-core
  Ubuntu 24.04 + Python 3.12
  Windows Server 2022 + Python 3.12

coverage
  suite branch-aware
  global >= 80 %
  domain >= 90 %

performance-smoke
  pytest -m performance
  benchmarks sintéticos pequeños no autoritativos

build-smoke
  sdist + wheel en Linux y Windows
  instalación del wheel en entornos limpios
  import, versión y ayuda de la CLI

gate
  consolidación obligatoria bajo el nombre CI · gate
```

### `.github/workflows/excel-com.yml`

Es manual y requiere un runner propio con etiquetas:

```text
self-hosted
Windows
X64
excel
```

Ese runner debe tener Python 3.12, PowerShell y Microsoft Excel operativo bajo una cuenta con
sesión interactiva habilitada para COM.

## 7. Ejecución local en Windows CMD

Desde la raíz del repositorio:

```bat
cd /d "C:\Trabajo\licitacion-2025-02-ma-dvc"
uv sync --locked --extra dev
call ".venv\Scripts\activate.bat"
```

Calidad estática y contratos:

```bat
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked python tools\config\validate_configuration.py
uv run --locked python tools\config\generate_schemas.py --check
uv run --locked python tools\schemas\generate_artifact_schemas.py --check
uv run --locked python tools\schemas\generate_run_schemas.py --check
uv run --locked python tools\schemas\generate_validation_schemas.py --check
```

Suite multiplataforma:

```bat
uv run --locked pytest -q -m "not performance and not excel_com"
```

Cobertura completa con ambas puertas:

```bat
uv run --locked python -m tools.ci.run_coverage_gate --output-dir _ci\coverage --global-min 80 --domain-min 90
```

Rendimiento sintético:

```bat
uv run --locked pytest -q -m performance
uv run --locked python -m tools.ci.run_smoke_benchmarks --config config\performance\ci_smoke.toml --output-dir _ci\benchmarks
```

Build y smoke install local:

```bat
rmdir /s /q dist 2>nul
rmdir /s /q _ci\smoke-venv 2>nul
rmdir /s /q _ci\smoke-install 2>nul
uv run --locked python -m build
uv run --locked python -m tools.ci.smoke_install --dist-dir dist --venv-dir _ci\smoke-venv --evidence-dir _ci\smoke-install --python-version 3.12
```

Integración Excel opcional, únicamente en un equipo Windows con Excel:

```bat
set RUN_EXCEL_COM_TESTS=1
uv run --locked pytest -q -m excel_com
set RUN_EXCEL_COM_TESTS=
```

## 8. Política de Pull Request

Antes de abrir el PR:

```bat
git status --short
git diff --check
uv run --locked pre-commit run --all-files
uv run --locked pre-commit run --hook-stage pre-push --all-files
```

### Restricción actual del plan GitHub

El repositorio es privado y actualmente opera bajo un plan que no habilita protección de ramas ni
required status checks para repositorios privados. Por ello, mientras se mantenga esa restricción,
la política obligatoria de merge es manual:

1. no fusionar un Pull Request si `CI · gate` no terminó en `success` sobre el último commit;
2. comprobar que el check corresponde al SHA más reciente del PR;
3. conservar el enlace a la ejecución verde en la revisión o registro de cierre;
4. no considerar Excel COM un requisito para PR normales.

Cuando el repositorio disponga de GitHub Pro, Team o Enterprise, se debe configurar `CI · gate`
como required status check para `dev` y `main`. La imposibilidad actual de imponerlo desde la
plataforma es una restricción externa de gobernanza y no una falla del workflow.

El baseline `tests/golden/2026S1/expected_totals.json` solo se modifica mediante un PR dedicado que
explique causa, impacto mensual, tolerancias y aprobación técnica.

## 9. Criterio de cierre de la Fase 11

La fase queda cerrada cuando:

1. `CI · gate` termina en verde en Ubuntu y Windows con Python 3.12;
2. Ruff y formato no reportan hallazgos;
3. mypy entrega cero errores en el alcance configurado;
4. la suite multiplataforma completa pasa;
5. cobertura global y del dominio superan sus mínimos;
6. golden 2026S1 y schemas permanecen estables;
7. los benchmarks sintéticos pasan y publican evidencia no autoritativa;
8. el sdist y wheel se construyen e instalan en un entorno limpio;
9. la política de merge impide fusionar sin `CI · gate` verde; cuando el plan lo habilite, el
   check queda además protegido técnicamente.
