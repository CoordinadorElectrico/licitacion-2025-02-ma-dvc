# Licitación de Suministro 2025/02 — MA y DVC

Aplicación Python para calcular mensualmente el **Mecanismo Especial de Ajuste de Precios (MA)** y la **Diferencia de Valorización del Contrato (DVC)** de la Licitación de Suministro 2025/02.

> Repositorio privado de uso institucional del Coordinador Eléctrico Nacional.

## Propósito

El sistema implementa un proceso reproducible y auditable para:

```text
CMg 15min
→ PrecioEnergía, PCi y MAi
→ retiros asignados al contrato
→ factores de referenciación y pérdidas
→ energía en punto de compra
→ energía equivalente
→ DVC 15min
→ DVC horario operacional
→ DVC mensual
```

La regla económica central es:

```text
valorizar cada intervalo de 15 minutos
→ consolidar después a hora y mes
```

## Estado de `v0.4.0`

La versión en desarrollo incorpora:

- paquete Python instalable y comando `ma-dvc`;
- configuración contractual tipada;
- CPI y modulación con trazabilidad y vigencia;
- calendario operacional para días de 23, 24 y 25 horas;
- motor de PrecioEnergía, PCi y MAi en Python puro;
- artefactos productivos con schema versionado;
- motor DVC modular y testeable;
- fronteras voluminosas optimizadas con presupuestos de rendimiento;
- corridas inmutables con `run_id`, snapshots, manifests, verificación y publicación;
- controles de paridad contra el baseline de enero–junio de 2026.

La versión estable publicada continúa siendo `v0.3.1` hasta completar el proceso de release.

## Metodología

### Precio de energía indexado

El precio mensual se deriva desde el precio base adjudicado y la ventana CPI definida por el contrato:

```text
PrecioEnergía(m)
=
P0 × [a1 × Index_1(m)/Index_1(0) + a2 × Index_2(m)/Index_2(0)]
```

Para la Licitación 2025/02:

```text
P0 = 98,699 US$/MWh
a1 = 0
a2 = 1
ventana CPI = 6 meses
rezago = 3 meses
```

### Mecanismo de ajuste

Con `PMMe = 86,072 US$/MWh`, los límites se derivan desde la configuración:

```text
0,3 × PMMe = 25,8216
0,5 × PMMe = 43,0360
1,5 × PMMe = 129,1080
1,7 × PMMe = 146,3224
```

Para cada intervalo:

```text
MAi = PCi − PrecioEnergía(m)
```

### Energía equivalente y DVC

```text
E_asignada = E_retiro × factor_asignacion
E_referenciada_k = E_asignada × FR_k
E_punto_compra_k = E_referenciada_k × factor_perdidas
factor_modulacion_k = fm_k / fm_PO
Eeq_k [MWh] = E_punto_compra_k [kWh] × factor_modulacion_k / -1000
DVC_k [US$] = Eeq_k [MWh] × MAi [US$/MWh]
```

La DVC horaria es la suma de los intervalos ya valorizados.

## Instalación

Requisitos:

```text
Windows 11 o Linux para el núcleo Python
Python 3.12
uv 0.12.x
Microsoft Excel solo para controles opcionales y revisión de reportes
```

Desde CMD de Windows:

```bat
cd /d "C:\Trabajo\licitacion-2025-02-ma-dvc"
uv sync --extra dev --locked
call ".venv\Scripts\activate.bat"
ma-dvc version
```

Esperado:

```text
ma-dvc 0.4.0-dev
```

## Configuración

La fuente contractual principal es:

```text
config/contracts/licitacion_2025_02.toml
```

Referencias:

```text
config/calendar/exceptions.toml
config/references/cpi.toml
config/references/modulation.toml
inputs/reference/
```

Validación:

```bat
ma-dvc config check
```

Los parámetros críticos se derivan desde el perfil contractual; no deben duplicarse en scripts, gráficos o fórmulas Excel.

## Operación mensual

La ejecución productiva crea una carpeta nueva e inmutable por intento. Antes de calcular:

```bat
ma-dvc doctor 2026-06 --contract licitacion_2025_02
ma-dvc plan 2026-06 --contract licitacion_2025_02
```

Corrida completa:

```bat
ma-dvc run 2026-06 --contract licitacion_2025_02
```

La salida queda segregada por contrato, período y `run_id`:

```text
runs/licitacion_2025_02/202606/<run_id>/
```

Cada corrida registra snapshots o referencias de insumos, configuración efectiva, código,
intermedios, outputs, logs, validaciones, entorno y un `run_manifest.json` sellado con SHA-256.
Una corrida anterior nunca se reabre ni se sobrescribe.

Inspección, verificación y publicación explícita:

```bat
ma-dvc runs list 2026-06
ma-dvc runs show 2026-06 --run <run_id>
ma-dvc verify "runs\licitacion_2025_02\202606\<run_id>"
ma-dvc publish 2026-06 --run <run_id>
```

`publish` solo acepta una corrida completa, `VALIDATED`, verificada, producida desde Git limpio,
con insumos inmovilizados y presupuestos mínimos de rendimiento aprobados. La corrida sellada no
se modifica: la publicación crea un registro inmutable separado y actualiza únicamente un puntero
`current.json`.

El entregable externo es un único paquete oficial mensual, construido exclusivamente desde la
publicación vigente bajo `runs/_published`:

```bat
ma-dvc package 2026-06 --contract licitacion_2025_02 --run <run_id>
ma-dvc verify "packages\official\licitacion_2025_02\202606\<paquete>.zip"
```

El ZIP reúne el informe Excel consolidado, CSV canónicos, parámetros aplicados, controles,
manifest de insumos por hash, configuración fuente, schemas, código soportado, wheel, lockfile,
requirements, SBOM SPDX y checksums. No incorpora insumos brutos, rutas personales, `.git`,
`.venv`, respaldos ni código legacy. El hash del ZIP se entrega en un sidecar externo para evitar
una dependencia circular.

El modo anterior que escribe directamente en `data/` y `reports/` queda disponible solo para
diagnóstico transitorio:

```bat
ma-dvc run 2026-06 --in-place
```

No es publicable.

Guía operativa: `docs/OPERACION_MENSUAL.md`.


## Controles formales

Cada corrida completa ejecuta controles independientes de versiones anteriores y genera:

```text
validation/validation_report.json
validation/validation_report.csv
validation/validation_report.xlsx
```

Las categorías cubren insumos, coherencia licitación–contrato, precio/MA, energía, calendario,
DVC, rendimiento e integridad. Los estados son `PASS`, `WARNING` y `FAIL`; la política productiva
exige `PASS` para publicación oficial. La verificación criptográfica posterior al sellado se
mantiene separada de la elegibilidad previa al sellado.

```bat
ma-dvc validate run 2026-06 --run <run_id>
```

## Artefactos productivos

Los schemas canónicos `2.0.0` son:

```text
ma_interval
assigned_withdrawal_interval
purchase_point_energy_interval
dvc_interval
dvc_hour
```

Cada CSV declara `schema_version` y `artifact_type`, usa encabezados exactos y se valida mediante Pydantic.

La exportación a layout anterior se origina desde una corrida inmutable validada:

```bat
ma-dvc export 2026-06 --schema v0.3 --run <run_id>
ma-dvc verify "exports\v0.3\licitacion_2025_02\202606\<run_id>"
```

No recalcula resultados ni habilita una metodología alternativa. La salida contiene ocho
artefactos, `export_manifest.json`, hashes, cardinalidades y una explicación explícita de los
aliases legacy. El modo `--in-place` se conserva solo como transición no publicable.

## Calendario operacional

La identidad temporal es:

```text
fecha_operacional + hora_operacional + cuarto_hora
```

`timestamp_referencia` es auxiliar. Esta definición permite representar correctamente días con cambio de hora.

## Excel

La plantilla MA continúa siendo útil para:

```text
formato institucional;
gráficos y presentación;
control independiente Python/Excel.
```

Ya no es necesaria para calcular PrecioEnergía, PCi, MAi o DVC. La fuente de verdad es el motor Python y la configuración contractual.

## Reutilización para futuras licitaciones

El núcleo económico está separado del perfil de la Licitación 2025/02. Para una licitación futura con la misma estructura metodológica se deberá crear un nuevo perfil contractual y sus referencias, sin copiar fórmulas dentro de los scripts.

El selector contractual ya está disponible mediante `ma-dvc contracts`, `--contract` y los comandos `plan`/`run`. Cada perfil declara sus parámetros, referencias y archivos de configuración del workflow. Las corridas quedan separadas físicamente por `contract_id`, período y `run_id`. Los schemas horarios actuales reflejan la estructura Z2/Z3; una topología zonal distinta requerirá una evolución explícita del schema, no un cambio oculto.

## Estructura principal

```text
config/                    configuración contractual y schemas
inputs/                    maestros y referencias controladas
src/licitacion_2025_02/
├── domain/                reglas económicas puras
├── application/           servicios de aplicación
├── infrastructure/        archivos, Excel, hashes y logging
├── steps/                 etapas operativas
├── pipelines/             orquestadores
└── legacy/                referencia histórica fuera del producto
tests/                     pruebas unitarias, integración y regresión
tools/                     validadores y generadores controlados
templates/                 plantillas de presentación
runs/                      corridas inmutables, content store y publicaciones locales
```

## Calidad y CI

La integración continua ejecuta calidad estática, schemas, pruebas Linux/Windows con Python 3.12,
puertas de cobertura, regresión 2026S1, benchmarks sintéticos, build y smoke install. El check
consolidado de aceptación es `CI · gate`. Mientras el repositorio privado opere bajo un plan
sin protección de ramas, su exigencia se aplica mediante la política manual de merge documentada
en `docs/PRUEBAS_CI.md`.

Validación local equivalente:

```bat
uv sync --locked --extra dev
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked python -m tools.ci.run_coverage_gate --global-min 80 --domain-min 90
uv run --locked pytest -q -m performance
uv run --locked python -m tools.ci.run_smoke_benchmarks
uv run --locked python -m build
```

El baseline económico está en `tests/golden/2026S1/expected_totals.json` y no se modifica para
hacer pasar una prueba. Los benchmarks de CI son alarmas no autoritativas; la comparación formal
de rendimiento se ejecuta sobre la misma máquina, los mismos insumos y corridas frías/calientes
repetidas.

Guía completa: `docs/PRUEBAS_CI.md`.

## Documentación esencial

```text
docs/ESPECIFICACION_METODOLOGICA.md
docs/CONTRATO_DATOS.md
docs/ARQUITECTURA.md
docs/OPERACION_MENSUAL.md
docs/ESQUEMAS_ARTEFACTOS.md
docs/PRUEBAS_CI.md
```

## Datos y resultados

Se versionan:

```text
src/
config/
docs/
tests/
tools/
templates/
inputs/master/
inputs/annual/
inputs/semester/
inputs/reference/
```

No se versionan:

```text
data/raw/
data/staging/
data/processed/
reports/
inputs/monthly/
_runs/
exports/
.venv/
```

## Autoría y mantenimiento

El desarrollo técnico principal está registrado en `AUTHORS.md` y `.github/CODEOWNERS`. La titularidad y condiciones de distribución son las que determine el Coordinador Eléctrico Nacional.
