# Guía del operador

## 1. Objetivo y audiencia

Esta guía explica cómo preparar, ejecutar, validar, publicar y empaquetar el cálculo mensual MA/DVC de la Licitación de Suministro 2025/02. Está orientada a operadores, revisores técnicos y responsables de continuidad que no necesitan conocer la implementación interna.

La fuente de verdad es la corrida inmutable producida por `ma-dvc`; los archivos `data/` y `reports/` del modo `--in-place` son solo diagnósticos.

## 2. Qué calcula el sistema

El proceso determina para cada intervalo operacional de 15 minutos:

1. precio mensual indexado del contrato;
2. PCi y MAi por zona;
3. retiro regulado atribuible a la licitación;
4. energía referenciada y ajustada por pérdidas;
5. energía equivalente en punto de compra;
6. DVC por intervalo, hora operacional, zona y mes.

Para distribuidoras no directas se aplica la asignación mensual DX/MCYF. CGE Z2 y CGE Z3 se tratan como asignación directa porque la fuente operacional ya identifica su participación de la licitación.

## 3. Requisitos

```text
Python 3.12
uv 0.12.2 compatible con el lockfile
Git disponible
espacio libre suficiente para snapshots
Windows 11 o Linux para el núcleo
Microsoft Excel solo para revisión o validación COM opcional
```

En Windows use exclusivamente CMD. El CLI inicializa UTF-8 estricto y no requiere `chcp`, `PYTHONUTF8` ni `PYTHONIOENCODING`.

### 3.1 Interfaces operacionales

`v0.5.0` ofrece dos interfaces soportadas sobre la misma `AppFacade`:

- **GUI Flet portable** para ingreso de insumos, preflight, ejecución, progreso, historial, resultados, publicación y diagnóstico;
- **CLI `ma-dvc`** para automatización, soporte, operación avanzada y reproducción exacta.

La GUI no invoca la CLI como proceso hijo y ninguna presentación contiene fórmulas económicas. Consulte [Inicio rápido para operadores](INICIO_RAPIDO.md) y [Experiencia de usuario](GUI_UX.md).

En modo portable, el bundle del producto se conserva intacto. Código y recursos se materializan en `%LOCALAPPDATA%\MA-DVC\runtime\0.5.0`; inputs mensuales y semestrales se incorporan allí mediante la pantalla **Insumos**. Runs, packages, logs y exportaciones permanecen en el workspace externo.

## 4. Instalación y comprobación

```bat
cd /d C:\Trabajo\licitacion-2025-02-ma-dvc
uv sync --locked --extra dev
call .venv\Scripts\activate.bat
ma-dvc version --verbose
ma-dvc contracts list
ma-dvc contracts show licitacion_2025_02
ma-dvc config check --contract licitacion_2025_02
ma-dvc workspace show --prepare
```
El workspace predeterminado vive fuera del repositorio: `%LOCALAPPDATA%\MA-DVC`. Para otra unidad o carpeta autorizada use `set "MA_DVC_WORKSPACE=D:\MA-DVC"`; `--runs-dir` se conserva como override explícito.
Una advertencia de CPI futuro puede ser aceptable si el mes procesado tiene una ventana completa. Un `FAIL` impide operar.

## 5. Variables del período

Para julio de 2026:

```bat
set "PERIOD=2026-07"
set "YYYYMM=202607"
set "YYMM=2607"
set "CONTRACT=licitacion_2025_02"
```

Convenciones:

```text
YYYYMM  carpetas y artefactos mensuales
YYMM    nombres heredados de ciertos archivos fuente
S1/S2   semestre operacional, por ejemplo 2026S1
```

## 6. Dónde se configuran los parámetros

| Archivo | Responsabilidad | Cuándo cambiarlo |
|---|---|---|
| `config/contracts/licitacion_2025_02.toml` | precio base, indexación, PMMe, bandas, puntos de oferta, signos y tolerancias | solo ante antecedente contractual aprobado |
| `config/tenders/licitacion_2025_02.toml` | zonas, distribuidoras, métodos de asignación, ofertas y fuentes de datos | cambio estructural de licitación |
| `config/references/cpi.toml` | registro, vigencia, archivo y SHA-256 del CPI | incorporación o sustitución oficial |
| `inputs/reference/cpi/cpi_cne.csv` | observaciones mensuales CPI y su fuente | cuando existe un nuevo valor trazable |
| `config/references/modulation.toml` | datasets de modulación y vigencias | nueva resolución o período de aplicación |
| `inputs/reference/modulation/` | factores de modulación versionados | junto con el registro y hash |
| `config/calendar/exceptions.toml` | días con 23/25 horas y cobertura | cambio oficial o corrección documentada |
| `config/validation/default.toml` | severidades y tolerancias de validación | cambio de política aprobado |
| `config/performance/budgets.toml` | presupuestos mínimos de publicación | cambio sustentado por benchmark formal |
| `config/external_package.toml` | contenido y seguridad del paquete oficial | cambio de política de distribución |
| `config/*.json` | rutas y nombres de etapas operativas | evolución de workflow, no dato mensual |

No duplique estos valores en código, scripts ad hoc o planillas. Cuando cambia una referencia con SHA-256, actualice archivo y registro en el mismo commit.

## 7. Insumos requeridos

### 7.1 Mensuales y raw

Para `{YYYYMM}` y `{YYMM}`:

```text
data/raw/{YYYYMM}/cmg/cmg{YYMM}_15min_formateado.csv

data/raw/{YYYYMM}/balance/
├── Medidas_Valorizadas_15min_Norte Distribución.csv
└── Medidas_Valorizadas_15min_Sur Distribución.csv

inputs/monthly/{YYYYMM}/dvc/asignacion_dx/
└── Asignacion DX {YYMM}Def.csv
```

Los nombres exactos de los balances se leen desde `config/dvc_extract_retiros.json`.

### 7.2 Semestrales

Para `{SEMESTER}`, por ejemplo `2026S1`:

```text
inputs/semester/{SEMESTER}/dvc/factores_referenciacion/
└── FR_Tablas_1erSem2026.xlsx

inputs/semester/{SEMESTER}/dvc/diccionario_barras_retiro/
└── diccionario_barras_retiro_fr__{SEMESTER}.csv

inputs/semester/{SEMESTER}/dvc/puntos_compra/
└── puntos_compra_licitacion_2025_02__{SEMESTER}.csv
```

Para segundo semestre, el workbook configurado es `FR_Tablas_2doSem2026.xlsx`.

### 7.3 Anuales

```text
inputs/annual/{YYYY}/dvc/restricciones_cge/
└── restricciones_puntos_compra_cge__{YYYY}.csv

inputs/annual/{YYYY}/dvc/perdidas_zonales/
└── {YYYY}-ART-Perdidas Zonales.xlsx
```

### 7.4 Versionados

```text
inputs/master/dvc/propietarios_objetivo_licitacion_2025_02.csv
inputs/reference/cpi/cpi_cne.csv
inputs/reference/modulation/*.csv
templates/ma/MA_Licitacion2025_02_template.xlsx
```

## 8. Reglas para recibir o corregir un insumo

1. Conserve el nombre y la versión recibida fuera de Git cuando sea mensual.
2. No edite silenciosamente el archivo una vez iniciada una corrida.
3. Si existe una corrección, incorpórela como nuevo insumo y cree una nueva corrida.
4. No reutilice un `run_id` ni sobrescriba una publicación.
5. Verifique período, encabezados, codificación y cardinalidad antes de ejecutar.
6. No agregue archivos raw o mensuales al repositorio.

## 9. Diagnóstico previo

```bat
ma-dvc doctor %PERIOD% --contract %CONTRACT%
```

`doctor` revisa Git, versión de Python, archivos requeridos, permisos, espacio libre, hardlinks, longitudes de ruta y presupuesto de snapshot. Revise cada `WARNING`; un `FAIL` bloquea la operación.

Luego:

```bat
ma-dvc plan %PERIOD% --contract %CONTRACT%
```

El plan valida el grafo y muestra etapas `READY`, `CACHED`, `STALE` o `BLOCKED` sin calcular.

## 10. Corrida productiva

```bat
ma-dvc run %PERIOD% --contract %CONTRACT%
```

El modo predeterminado usa `content_store`, inmoviliza inputs por SHA-256 y crea:

```text
runs/{contract_id}/{YYYYMM}/{run_id}/
├── inputs/
├── intermediate/
├── outputs/
├── logs/
├── validation/
├── internal/
├── run_manifest.json
└── run_manifest.sha256
```

Estados principales:

| Estado | Significado |
|---|---|
| `COMPLETED` | cálculo completo y sellado; lifecycle pendiente |
| `VALIDATED` | compatibilidad histórica de corridas anteriores a v0.5.0 |
| `FAILED` | cálculo sellado con error y evidencia disponible |

Use `--allow-dirty` o `--snapshot-mode reference` solo para diagnóstico; esas corridas no son publicables.

## 11. Ejecución y reanudación multiperíodo
Ejecute los meses en orden secuencial y con checkpoint persistente:

```bat
ma-dvc run-range 2026-01 2026-07 --contract %CONTRACT%
```
Tras un fallo, reutilice los meses `COMPLETED` y continúe desde el primero pendiente:

```bat
ma-dvc run-range 2026-01 2026-07 --contract %CONTRACT% --resume --batch <batch_id>
```
El `batch_manifest.json` registra intentos, `run_id`, errores y siguiente acción. No use `--continue-on-error` salvo que necesite obtener evidencia de todos los meses fallidos en una misma pasada.

## 12. Inspección y verificación

```bat
ma-dvc runs list --from 2026-01 --to 2026-07 --contract %CONTRACT%
ma-dvc runs show %PERIOD% --contract %CONTRACT% --run current
ma-dvc runs use %PERIOD% --contract %CONTRACT% --run latest
ma-dvc runs open %PERIOD% --contract %CONTRACT% --run current --artifact technical
ma-dvc verify "runs\%CONTRACT%\%YYYYMM%\<run_id>"
```

`latest` es la última corrida sellada, `current` la selección operacional y `published` la publicación vigente. Los aliases son índices JSON, no symlinks. `verify` confirma integridad, no aprobación regulatoria.

## 13. Validación formal

```bat
ma-dvc validate run %PERIOD% --contract %CONTRACT% --run <run_id>
```

Revise dentro de `validation/`:

```text
validation_report.json
validation_report.csv
validation_report.xlsx
```

La validación económica no incluye performance. Para reevaluar únicamente las métricas selladas:

```bat
ma-dvc performance assess %PERIOD% --contract %CONTRACT% --run <run_id>
```

## 14. Finalización y publicación

```bat
ma-dvc finalize run %PERIOD% --contract %CONTRACT% --run <run_id>
ma-dvc finalize range 2026-01 2026-07 --contract %CONTRACT% --batch <batch_id>
```

La finalización ejecuta verify, validación económica, performance, elegibilidad, publicación, package y verificación. Es idempotente y conserva todos los registros previos. `publish` permanece disponible tras una decisión de elegibilidad vigente.

La publicación crea una copia inmutable bajo:

```text
runs/_published/{contract_id}/{YYYYMM}/{run_id}/
```

`current.json` identifica la publicación vigente; las anteriores permanecen disponibles. Nunca elimine una publicación reemplazada mientras sea parte de la trazabilidad.

## 15. Paquete oficial

`finalize run` construye o reutiliza el package oficial. El comando directo continúa disponible:

```bat
ma-dvc package %PERIOD% --contract %CONTRACT% --run <run_id>
```

Solo se empaqueta la publicación `current`. Verifique:

```bat
ma-dvc verify "packages\official\%CONTRACT%\%YYYYMM%\<paquete>.zip"
certutil -hashfile "packages\official\%CONTRACT%\%YYYYMM%\<paquete>.zip" SHA256
```

El ZIP y su sidecar deben distribuirse juntos. La guía de distribución está en [Publicación de resultados](PUBLICACION_RESULTADOS.md).

## 16. Modo diagnóstico `--in-place`

```bat
ma-dvc run %PERIOD% --contract %CONTRACT% --in-place
```

Escribe en `data/` y `reports/`, no crea una evidencia publicable y no debe usarse para resultados oficiales.

## 17. Exportación de compatibilidad

```bat
ma-dvc export %PERIOD% --contract %CONTRACT% --schema v0.3 --run <run_id>
ma-dvc verify "exports\v0.3\%CONTRACT%\%YYYYMM%\<run_id>"
```

La exportación no recalcula y no constituye una metodología alternativa.

## 18. Incidencias frecuentes

| Síntoma | Acción |
|---|---|
| `doctor` informa input faltante | corrija la ruta exacta del período; no use un archivo de otro mes |
| Git dirty | confirme cambios, commit o restaure; no use `--allow-dirty` para publicación |
| ventana CPI incompleta | incorpore la observación oficial y actualice el hash |
| modulación ambigua | revise vigencias en `config/references/modulation.toml` |
| factor FR no suma 1 | revise workbook, diccionario y restricciones CGE |
| ruta Windows extensa | defina `MA_DVC_WORKSPACE` con una raíz corta y ejecute nuevamente `doctor` |
| carácter `�` o error de encoding | corrija el encoding declarado; no continúe con datos reemplazados |
| workspace no escribible | seleccione otra carpeta sin elevación y repita `workspace show --prepare` |
| corrida fallida | inspeccione logs y cree una nueva corrida; no edite la anterior |
| paquete rechazado | revise `package.json` y el archivo exacto indicado por el verificador |
| resultado distinto al baseline | detenga publicación y compare artefactos canónicos antes de ajustar tolerancias |

## 19. Checklist de cierre mensual

```text
[ ] Configuración PASS o WARNING justificado
[ ] Doctor y preflight sin FAIL
[ ] Corrida sellada en COMPLETED
[ ] Verify PASS
[ ] Validación económica PASS
[ ] Performance PASS
[ ] Elegibilidad PASS
[ ] Revisión de MA/DVC, desglose CNE y parámetros
[ ] Publicación activa sobre el run correcto
[ ] Aliases current y published verificados
[ ] Package VERIFIED y sidecar SHA-256 comprobado
[ ] Evidencia respaldada por canal institucional
[ ] Git permanece limpio
```

## 20. Operación desde la aplicación de escritorio

1. Inicie con `uv run --locked ma-dvc-gui` durante desarrollo.
2. En **Inicio**, confirme contrato, período, última corrida y siguiente acción.
3. En **Ejecutar**, complete contrato y período; ejecute primero el preflight.
4. Las operaciones largas se muestran en **Progreso** y no bloquean la interfaz. Solo se permite una operación productiva simultánea.
5. En **Corridas**, seleccione la corrida técnica o sus aliases `latest`, `current` y `published`.
6. En **Resultados**, revise precio indexado, energía, DVC y desglose CNE; abra el informe oficial desde el artefacto registrado.
7. En **Publicaciones**, use la finalización guiada. La corrida técnica, la publicación y el package permanecen diferenciados.
8. En **Diagnóstico**, revise configuración, workspace y evidencias antes de reintentar una operación fallida.

La cancelación es cooperativa: la solicitud se respeta en el siguiente punto seguro del núcleo. El log visible es incremental; el log técnico completo permanece en el workspace.

## 21. Distribución Windows portable

1. Verifique el sidecar SHA-256 externo del ZIP.
2. Descomprima la carpeta completa en una ruta escribible; no extraiga solamente `MA-DVC.exe`.
3. Inicie `MA-DVC.exe` con doble clic.
4. Seleccione los insumos mensuales desde su ubicación operacional externa.
5. Conserve `CHECKSUMS.sha256`, `PROVENANCE.json`, `VERSION.json`, `SBOM.spdx.json`, `SIGNING.json` y `ANTIVIRUS.json` junto al producto.

La distribución soporta Windows x64 y no requiere Python, uv, Git, PowerShell ni elevación. El workspace se crea fuera de la aplicación bajo `%LOCALAPPDATA%\MA-DVC`, salvo que `MA_DVC_WORKSPACE` defina otra carpeta. Si se mueve el producto, debe trasladarse la carpeta completa, incluidas DLL y `data/`.

El artifact descargado desde GitHub Actions se valida y desempaqueta desde CMD con `python -m tools.build.consume_ci_artifact`; el resultado útil queda en la subcarpeta `delivery`, junto al sidecar SHA-256 y la evidencia del build.

## 22. Ingreso auditable de insumos

Antes de ejecutar un período, use la pantalla **Insumos** o los comandos:

```bat
ma-dvc inputs sync "<raíz-fuente>" 2026-01 2026-07 --root "<raíz-operacional>" --contract licitacion_2025_02
ma-dvc inputs list 2026-07 --root "<raíz-operacional>" --contract licitacion_2025_02
ma-dvc inputs import 2026-07 --root "<raíz-operacional>" --contract licitacion_2025_02 --key <clave> --source "<archivo>"
```

`inputs sync` recorre un rango, deduplica los insumos semestrales y conserva el mismo contrato idempotente. El inventario declara ruta canónica, extensión, tamaño y SHA-256. El ingreso reutiliza un archivo idéntico, intenta hardlink en el mismo volumen y usa copia atómica como fallback. Un archivo distinto no se reemplaza sin confirmación explícita. La corrida posterior inmoviliza sus inputs en el snapshot de contenido.

Para julio–diciembre se requieren además los tres insumos semestrales `YYYYS2`. No continúe mientras el inventario esté `BLOCKED`.

## 23. Histórico y recálculo

Cada ejecución crea un `run_id` inmutable. En CLI, `--force` recalcula en una corrida nueva y conserva la anterior. En GUI, **Recalcular desde cero** expone el mismo contrato; **Reanudar rango** usa checkpoints y no repite meses completos. El catálogo muestra DVC total, versión, commit, estados de lifecycle y rutas. `current`, `latest` y `published` son índices JSON auditables.

```bat
ma-dvc runs list 2026-07 --root "<raíz-operacional>" --contract licitacion_2025_02
ma-dvc runs use 2026-07 --root "<raíz-operacional>" --contract licitacion_2025_02 --run <run_id>
```

## 24. Workspace Windows

La raíz canónica de operación en Windows es:

```text
%LOCALAPPDATA%\MA-DVC
```

Puede sobrescribirse temporalmente mediante `MA_DVC_WORKSPACE`. Esta raíz corta reduce el riesgo de superar el límite clásico de rutas durante el sellado, la publicación y el package. Las corridas productivas no deben almacenarse dentro del repositorio.

La aplicación separa:

```text
runs       corridas técnicas y publicaciones inmutables
packages   packages oficiales verificados
logs       logs de operación
exports    exportaciones solicitadas por el usuario
```

## 25. Lectura de estados en la GUI

`WARNING` permite continuar cuando no existe un `FAIL`; debe revisarse su impacto. `FAIL` bloquea la acción. `DIFERIDO` indica que el control se ejecuta después del sellado de la corrida, durante validación, performance, elegibilidad, publicación y package.

Al terminar el cálculo, **Abrir reporte técnico** permite revisar resultados, pero ese Excel no es el entregable oficial. Para obtener el informe publicable se debe usar **Finalizar corrida**. Recién entonces se habilitan **Abrir informe oficial** y **Abrir package oficial**.

## Parámetros desde v0.5.1

Los promedios CPI, el precio indexado y los productos por PMMe se redondean antes de calcular; consulte [Redondeo v0.5.1](REDONDEO_V0.5.1.md). Un formato de tres decimales no redondea CMg, MAi, energía o DVC. Mantenga corridas históricas y nuevas separadas; no reanude intermedios antiguos.
