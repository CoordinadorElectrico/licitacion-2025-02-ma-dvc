<p align="center"><img src="src/licitacion_2025_02/presentation/gui/assets/brand_mark.svg" alt="MA/DVC" width="92"></p>

<h1 align="center">MA/DVC · Licitación de Suministro 2025/02</h1>

<p align="center"><strong>Motor mensual auditable para calcular, validar, publicar y empaquetar resultados MA/DVC con trazabilidad contractual completa.</strong></p>

<p align="center"><a href="https://github.com/CoordinadorElectrico/licitacion-2025-02-ma-dvc/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/CoordinadorElectrico/licitacion-2025-02-ma-dvc/actions/workflows/ci.yml/badge.svg?branch=main"></a> <a href="https://github.com/CoordinadorElectrico/licitacion-2025-02-ma-dvc/actions/workflows/windows-portable.yml"><img alt="Windows portable" src="https://github.com/CoordinadorElectrico/licitacion-2025-02-ma-dvc/actions/workflows/windows-portable.yml/badge.svg?branch=main"></a> <a href="https://github.com/CoordinadorElectrico/licitacion-2025-02-ma-dvc/releases/tag/v0.5.0"><img alt="Release v0.5.0" src="https://img.shields.io/badge/release-v0.5.0-0B7285?style=flat-square"></a> <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white"> <img alt="Flet 0.86.5" src="https://img.shields.io/badge/Flet-0.86.5-0175C2?style=flat-square&logo=flutter&logoColor=white"> <img alt="Distribución controlada" src="https://img.shields.io/badge/distribuci%C3%B3n-controlada-7A1F1F?style=flat-square"></p>

> [!IMPORTANT]
> `v0.5.0` es una release de distribución controlada del Coordinador Eléctrico Nacional. El Excel oficial es una salida verificable del motor Python —no el motor económico— y el acceso al código no sustituye las autorizaciones aplicables a datos, resultados o distribución externa.

<p align="center"><img src="docs/assets/gui-dashboard-v0.5.0.png" alt="Dashboard de MA/DVC v0.5.0" width="1200"></p>

## Producto

`licitacion-2025-02-ma-dvc` automatiza el flujo mensual de MA y DVC de la Licitación `2025/02`: precio contractual indexado, CMg quinceminutal, PCi/MA, retiros regulados, asignación DX, FR, pérdidas, modulación, energía equivalente, DVC contractual, controles, informe oficial, publicación y package.

| Capacidad | `v0.5.0` |
|---|---|
| Interfaces | GUI Flet Material Design 3 y CLI Typer/Rich sobre la misma `AppFacade` |
| Operación | mes individual, recálculo inmutable, rango secuencial, checkpoints y reanudación |
| Identidad contractual | distribuidora, `SUM_..._A/B/C`, bloque, código CNE, suministrador y zona |
| Resultados | MA Z2/Z3, DVC 15 min/hora/mes, desglose CNE e informe oficial listo |
| Lifecycle | cálculo, validación económica, performance, elegibilidad, publicación y package separados |
| Windows | ZIP x64 portable, sin Python, `uv`, Git, PowerShell ni privilegios administrativos |
| Auditoría | configuración efectiva, inputs inmovilizados, manifests, lineage, SHA-256, SBOM y provenance |

## Flujo económico y contractual

```mermaid
flowchart LR
    A[Precio base + CPI] --> B[Precio indexado]
    C[CMg 15 min Z2/Z3] --> D[PCi y MA]
    E[Retiros regulados] --> F[Asignación contractual]
    F --> G[FR + pérdidas + modulación]
    G --> H[Energía equivalente]
    D --> I[DVC contractual 15 min]
    H --> I
    I --> J[Contrato y distribuidora]
    J --> K[Validación]
    K --> L[Publicación + package]
```

> [!NOTE]
> La identidad contractual se conserva hasta el DVC. Cada intervalo se valoriza primero; los bloques A/B/C y los totales por distribuidora se consolidan después.

## Perfil productivo

| Parámetro | Configuración |
|---|---|
| Contrato | `licitacion_2025_02` |
| Adjudicatario | Enel Generación Chile S.A. |
| Suministro | 1 de enero a 31 de diciembre de 2026 |
| Precio base | `98.699 US$/MWh` |
| Indexación | `a1 = 0`, `a2 = 1`; CPI de EE. UU., ventana de 6 meses y rezago de 3 meses |
| PMMe | `86.072 US$/MWh` |
| Zona 2 / Zona 3 | Alto Jahuel 220 kV / Charrúa 220 kV |
| Calendario | operacional; admite días de 23, 24 y 25 horas |

Las fuentes ejecutables son [el contrato](config/contracts/licitacion_2025_02.toml) y [el perfil de licitación](config/tenders/licitacion_2025_02.toml). Los parámetros críticos no se duplican en scripts ni planillas.

## Inicio rápido

### Aplicación Windows portable

1. Descargue `MA-DVC-0.5.0-windows-x64.zip` y su sidecar SHA-256 desde la release.
2. Verifique el checksum y extraiga la carpeta completa en una ubicación escribible.
3. Ejecute `MA-DVC.exe` con doble clic.
4. Revise **Diagnóstico**, incorpore los insumos en **Insumos** y ejecute siempre el preflight.
5. Siga el cálculo en **Progreso**; revise **Corridas**, **Resultados** y **Publicaciones**.

El workspace predeterminado es `%LOCALAPPDATA%\MA-DVC`. La aplicación administra `runs`, `packages`, `logs`, `exports` y el runtime materializado sin escribir sobre la carpeta portable.

### CLI reproducible

```bat
cd /d C:\Trabajo\licitacion-2025-02-ma-dvc
set "MA_DVC_WORKSPACE=%LOCALAPPDATA%\MA-DVC"
uv sync --locked --extra dev
uv run --locked ma-dvc workspace show --prepare
uv run --locked ma-dvc doctor 2026-07 --contract licitacion_2025_02
uv run --locked ma-dvc run 2026-07 --contract licitacion_2025_02
uv run --locked ma-dvc run-range 2026-01 2026-07 --contract licitacion_2025_02
uv run --locked ma-dvc runs list --from 2026-01 --to 2026-07 --contract licitacion_2025_02
uv run --locked ma-dvc finalize range 2026-01 2026-07 --contract licitacion_2025_02 --batch <batch_id>
```

Consulte [Inicio rápido](docs/INICIO_RAPIDO.md) para importar insumos, recalcular sin destruir el histórico y compartir el mismo workspace entre GUI y CLI.

## Corridas, aliases y lifecycle

```text
cálculo COMPLETED
        ↓
validación económica
        ↓
performance
        ↓
elegibilidad
        ↓
publicación
        ↓
package VERIFIED
```

- `latest`: última corrida técnica sellada;
- `current`: corrida seleccionada para la operación;
- `published`: publicación oficial vigente.

`run_id`, manifests y outputs son inmutables. `finalize run/range` es idempotente: repetirlo reutiliza validaciones, publicación y package compatibles sin recalcular MA/DVC.

## Informe oficial

| Hoja | Contenido |
|---|---|
| `Resumen` | precio, energía, horas, DVC Z2/Z3 y DVC total destacado |
| `MA_15min_Z2` / `MA_15min_Z3` | CMg, PCi, precio contractual, MA y gráficos por zona |
| `DVC_Bloques` | `SUM_..._A/B/C`, bloque, código CNE, suministrador y zona |
| `DVC_Contratos` | consolidado por distribuidora, código CNE y suministrador |
| `DVC_Distribuidoras` | total por distribuidora después de valorizar sus bloques |
| `Controles` / `Fuentes` / `Manifiesto` | validaciones, provenance y hashes |

El workbook utiliza zoom `80 %`, cuadrícula desactivada, formatos oficiales, valores sin fórmulas externas y validación automática de estructura, gráficos y conciliaciones. El package se bloquea si el informe requiere edición manual.

## Arquitectura

```text
GUI Flet ─┐
          ├─ AppFacade ─ casos de uso ─ dominio ─ infraestructura
CLI ──────┘
```

```text
config/  contratos, licitaciones, referencias, schemas y políticas
src/     dominio, aplicación, infraestructura y presentación
tests/   unitarios, integración, regresión, GUI, Excel y distribución
tools/   UAT, CI, release, build, baseline, validación y gobernanza
docs/    operación, metodología, arquitectura, publicación y ADR
```

La GUI no ejecuta la CLI como proceso hijo y ninguna capa de presentación implementa fórmulas económicas. Los inputs mensuales, raw data, corridas y packages permanecen fuera del producto versionado.

## Calidad y reproducibilidad

```bat
uv lock --check
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest -q -m "not performance and not excel_com"
uv run --locked python -m tools.docs.check_documentation
uv run --locked python -m tools.ci.run_coverage_gate --output-dir _ci\coverage --global-min 80 --domain-min 90
uv run --locked pytest -q -m performance
```

La release protege el baseline económico `2026S1`, la paridad GUI/CLI de julio, el rango enero–julio, la reanudación, el lifecycle idempotente, Microsoft Defender, SBOM, provenance y autoría Git. El pipeline soporta Authenticode cuando existen credenciales institucionales.

## Documentación

| Necesidad | Referencia |
|---|---|
| Comenzar a operar | [Inicio rápido](docs/INICIO_RAPIDO.md) · [Guía del operador](docs/GUIA_OPERADOR.md) |
| Metodología y datos | [Especificación metodológica](docs/ESPECIFICACION_METODOLOGICA.md) · [Contrato de datos](docs/CONTRATO_DATOS.md) |
| Arquitectura y UX | [Arquitectura](docs/ARQUITECTURA.md) · [GUI/UX](docs/GUI_UX.md) |
| Validación y publicación | [Validaciones y controles](docs/VALIDACIONES_Y_CONTROLES.md) · [Publicación](docs/PUBLICACION_RESULTADOS.md) |
| Replicación y release | [Replicabilidad externa](docs/REPLICABILIDAD_EXTERNA.md) · [UAT y release](docs/UAT_Y_RELEASE.md) |
| Gobernanza | [Gobernanza](docs/GOBERNANZA.md) · [Contribución](CONTRIBUTING.md) · [Seguridad](SECURITY.md) · [ADR](docs/adr/README.md) |

## Principios de operación

1. La configuración contractual es la fuente de verdad.
2. El cálculo económico se ejecuta en Python con política numérica explícita.
3. La identidad contractual se conserva hasta el DVC y se concilia contra el agregado.
4. Una corrida sellada no se modifica ni se sobrescribe.
5. El resultado oficial nace exclusivamente de una publicación verificada.
6. Una regresión no se oculta cambiando baseline o tolerancias.
7. La asistencia de IA no reemplaza revisión, autoría ni responsabilidad humana.

## Distribución y uso

La autoría se registra en [AUTHORS.md](AUTHORS.md), la revisión en [.github/CODEOWNERS](.github/CODEOWNERS), las vulnerabilidades en [SECURITY.md](SECURITY.md) y el alcance de distribución en [NOTICE.md](NOTICE.md). La ausencia de un archivo `LICENSE` no concede derechos de uso o redistribución.
