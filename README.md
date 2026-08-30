# Licitación de Suministro 2025/02 — MA y DVC

<p align="center"><strong>Motor mensual auditable para transformar insumos definitivos del mercado eléctrico en resultados MA/DVC reproducibles, trazables y directamente publicables.</strong></p>

<p align="center"><a href="https://github.com/CoordinadorElectrico/licitacion-2025-02-ma-dvc/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/CoordinadorElectrico/licitacion-2025-02-ma-dvc/actions/workflows/ci.yml/badge.svg?branch=main"></a> <a href="https://github.com/CoordinadorElectrico/licitacion-2025-02-ma-dvc/releases/tag/v0.4.10"><img alt="Release v0.4.10" src="https://img.shields.io/badge/release-v0.4.10-0B7285?style=flat-square"></a> <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white"> <img alt="Windows y Linux" src="https://img.shields.io/badge/plataformas-Windows%20%7C%20Linux-4C566A?style=flat-square"> <img alt="Distribución controlada" src="https://img.shields.io/badge/distribuci%C3%B3n-controlada-7A1F1F?style=flat-square"></p>

> [!IMPORTANT]
> `v0.4.10` es una release de distribución controlada del Coordinador Eléctrico Nacional. El Excel oficial es una salida verificable del motor Python —no el motor económico— y el acceso al código no reemplaza las autorizaciones aplicables a datos, resultados o distribución externa.

## Producto

`licitacion-2025-02-ma-dvc` automatiza el **Mecanismo Especial de Ajuste de Precios (MA)** y la **Diferencia de Valorización del Contrato (DVC)** de la Licitación `2025/02`. Integra precio indexado, CMg quinceminutal, asignación de retiros, FR, pérdidas, modulación, energía equivalente, valorización contractual CNE, validación, publicación y packaging.

| Dimensión | Estado en `v0.4.10` |
|---|---|
| Madurez | Producción estable / distribución controlada |
| Runtime | Python `3.12`; CLI `ma-dvc`; Windows y Linux |
| Granularidad | 15 minutos antes de cualquier agregación |
| Baseline | Release `v0.4.0` + ventana de regresión `2026S1` |
| Identidad contractual | Concesionaria, `SUM_..._A/B/C`, bloque, código CNE, suministrador y zona |
| Informe oficial | Workbook values-only, validado y listo para publicación |
| Resultado oficial | Corrida inmutable publicada + package mensual verificable |

## Capacidades

| Capacidad | Implementación |
|---|---|
| Cálculo económico | Política decimal explícita, calendario operacional y schemas versionados |
| DVC contractual | Valorización por identidad contractual antes de consolidar |
| Rendimiento | Fast paths posicionales, procesamiento por zona y agregación densa exacta |
| Trazabilidad | Configuración efectiva, inputs inmovilizados, lineage, manifests y SHA-256 |
| Publicación | Historial inmutable, `current.json` y package determinista |
| Calidad | Ruff, Mypy estricto, pytest, cobertura, performance, build y smoke install |
| Gobernanza | Allowlist Git y auditoría de author/committer en PR y release |
| Interfaces | CLI Typer/Rich estable y fachada compartida preparada para GUI Flet |

## Flujo económico y contractual

```mermaid
flowchart TD
    A[Precio base + CPI] --> B[Precio indexado]
    C[CMg 15 min Z2/Z3] --> D[PCi y MA por intervalo]
    E[Retiros regulados] --> F[Asignación contractual]
    F --> G[Concesionaria + SUM + bloque + código CNE + suministrador]
    G --> H[FR + restricciones + pérdidas]
    H --> I[Modulación + energía equivalente]
    D --> J[DVC contractual quinceminutal]
    I --> J
    J --> K[Consolidación por contrato y distribuidora]
    K --> L[Informe oficial + publicación + package]
```

> [!NOTE]
> La identidad contractual se conserva hasta el DVC. Cada intervalo se valoriza primero; los bloques A/B/C y los totales por distribuidora se agregan solamente después.

## Perfil productivo

| Parámetro | Configuración |
|---|---|
| Contrato | `licitacion_2025_02` |
| Adjudicatario | Enel Generación Chile S.A. |
| Suministro | 1 de enero a 31 de diciembre de 2026 |
| Precio base | `98.699 US$/MWh` |
| Indexación | `a1 = 0`, `a2 = 1`, CPI de EE. UU.; ventana de 6 meses y rezago de 3 meses |
| PMMe | `86.072 US$/MWh` |
| Zona 2 / Zona 3 | Alto Jahuel 220 kV / Charrúa 220 kV |
| Calendario | Operacional; admite días de 23, 24 y 25 horas |

Las fuentes ejecutables son [el contrato](config/contracts/licitacion_2025_02.toml) y [el perfil de licitación](config/tenders/licitacion_2025_02.toml). Los parámetros críticos no se duplican en scripts ni planillas.

## Informe oficial listo para publicación

| Hoja | Propósito |
|---|---|
| `Resumen` | Precio, energía, horas, DVC Z2/Z3 y DVC total |
| `MA_15min_Z2` / `MA_15min_Z3` | Un registro por intervalo; CMg, PCi, precio, MA y dos gráficos por zona |
| `DVC_Bloques` | `SUM_..._A/B/C`, bloque, código CNE, suministrador y zona |
| `DVC_Contratos` | Consolidado por concesionaria, código CNE y suministrador |
| `DVC_Distribuidoras` | Total por distribuidora, sumando A/B/C después de valorizar |
| `Controles` / `Fuentes` / `Manifiesto` | Validaciones, provenance y hashes |

El workbook aplica zoom `80 %`, cuadrícula desactivada, formatos oficiales y DVC final rojo; conserva la precisión subyacente, contiene solo valores y bloquea el package cuando `manual_edit_required = true`. El inventario completo está en [Publicación de resultados](docs/PUBLICACION_RESULTADOS.md).

## Inicio rápido

```bat
cd /d C:\Trabajo\licitacion-2025-02-ma-dvc
uv sync --locked --extra dev
uv run --locked ma-dvc workspace show --prepare
uv run --locked ma-dvc config check --contract licitacion_2025_02
uv run --locked ma-dvc doctor 2026-06 --contract licitacion_2025_02
uv run --locked ma-dvc run-range 2026-01 2026-06 --contract licitacion_2025_02
uv run --locked ma-dvc runs list --from 2026-01 --to 2026-06 --contract licitacion_2025_02
uv run --locked ma-dvc runs use 2026-06 --contract licitacion_2025_02 --run latest
uv run --locked ma-dvc runs open 2026-06 --contract licitacion_2025_02 --run current --artifact technical
uv run --locked ma-dvc finalize range 2026-01 2026-06 --contract licitacion_2025_02
```

El runtime negocia UTF-8 estricto automáticamente. En Windows, corridas y packages se escriben por defecto bajo `%LOCALAPPDATA%\CoordinadorElectrico\ma-dvc`; `MA_DVC_WORKSPACE` permite fijar otra raíz externa.

```text
cálculo COMPLETED → validación económica → performance → elegibilidad → publicación → package
```

`run-range` persiste checkpoints y reanuda sin repetir meses completos. `finalize run/range` ejecuta verify → validate → eligibility → publish → package → verify de forma idempotente; la reevaluación de performance nunca recalcula MA/DVC.

## Repositorio, seguridad y calidad

```text
config/  contratos, licitaciones, referencias, schemas y políticas
src/     dominio, aplicación, infraestructura y adaptadores de presentación
tests/   unitarios, integración, golden, Excel, performance y smoke
tools/   validación, CI, documentación, baseline y gobernanza Git
docs/    operación, metodología, arquitectura, publicación y ADR
```

Inputs mensuales, raw data, `runs/` y `packages/` permanecen fuera del producto versionado. El package excluye rutas personales, `.git`, `.venv`, respaldos, caches y archivos no autorizados. La puerta `CI · gate` exige autoría, calidad estática, tests, cobertura, performance y build; la regresión se compara contra [el baseline liberado de `v0.4.0`](tests/golden/2026S1/released_v0.4.0.json).

## Documentación

| Necesidad | Documento |
|---|---|
| Operación y metodología | [Guía del operador](docs/GUIA_OPERADOR.md) · [Especificación metodológica](docs/ESPECIFICACION_METODOLOGICA.md) |
| Datos y arquitectura | [Contrato de datos](docs/CONTRATO_DATOS.md) · [Arquitectura](docs/ARQUITECTURA.md) · [GUI/UX](docs/GUI_UX.md) |
| Gates, regresión y rendimiento | [Validaciones y controles](docs/VALIDACIONES_Y_CONTROLES.md) |
| Workbook, publicación y package | [Publicación de resultados](docs/PUBLICACION_RESULTADOS.md) |
| Replicación y releases | [Replicabilidad externa](docs/REPLICABILIDAD_EXTERNA.md) · [UAT y release](docs/UAT_Y_RELEASE.md) |
| Gobernanza e historial | [Gobernanza](docs/GOBERNANZA.md) · [CONTRIBUTING](CONTRIBUTING.md) · [ADR](docs/adr/README.md) · [CHANGELOG](CHANGELOG.md) |

## Principios no negociables

1. La configuración contractual es la fuente de verdad.
2. El cálculo económico se ejecuta en Python con política numérica explícita.
3. La identidad contractual se conserva hasta el DVC; la agregación ocurre después.
4. Una corrida sellada no se reabre, modifica ni sobrescribe.
5. El resultado oficial nace exclusivamente de una publicación verificada.
6. Una regresión no se oculta cambiando el baseline o la tolerancia.
7. La asistencia de IA no reemplaza revisión, autoría ni responsabilidad humana.

## Gobernanza y distribución

La autoría se registra en [AUTHORS.md](AUTHORS.md), la revisión en [.github/CODEOWNERS](.github/CODEOWNERS), las vulnerabilidades en [SECURITY.md](SECURITY.md) y el alcance de uso en [NOTICE.md](NOTICE.md). La ausencia de un archivo `LICENSE` no concede derechos de uso o redistribución.

## Aplicación de escritorio Flet

La interfaz gráfica de `v0.5.0` consume la misma `AppFacade` que la CLI Typer/Rich. No ejecuta la CLI como proceso hijo, no replica fórmulas y no modifica corridas selladas.

```bat
uv sync --locked --extra dev --extra excel-com
uv run --locked ma-dvc-gui --check
uv run --locked ma-dvc-gui
```

La aplicación ofrece dashboard, preflight, ejecución mensual o por rango, progreso estructurado, catálogo de corridas, resultados MA/DVC, desglose CNE, finalización, apertura de artefactos y diagnóstico. La CLI continúa disponible sin cambios mediante `ma-dvc`.

## Distribución Windows portable

El producto operativo se entrega como un ZIP `MA-DVC-<versión>-windows-x64.zip`. La carpeta descomprimida contiene `MA-DVC.exe`, runtime embebido, DLL, `data/`, configuración contractual, referencias, plantilla Excel, SBOM, provenance y checksums. El operador inicia por doble clic y no necesita Python, uv, Git, PowerShell, privilegios administrativos ni el repositorio.

```bat
uv run --locked python -m tools.build.windows_portable --clean
uv run --locked python -m tools.build.verify_portable --archive "<ZIP>"
uv run --locked python -m tools.build.portable_smoke --archive "<ZIP>"
uv run --locked python -m tools.build.consume_ci_artifact --artifact "<ARTIFACT_ACTIONS.zip>" --output-dir "<DESTINO>"
```

Los insumos mensuales permanecen externos. El ZIP y su sidecar `.sha256.txt` se distribuyen juntos; la firma Authenticode y Microsoft Defender son gates obligatorios del candidato final de release.
