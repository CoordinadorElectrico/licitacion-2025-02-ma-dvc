# Replicabilidad externa

## 1. Objetivo

Este documento define cómo un revisor autorizado puede verificar el paquete oficial y, cuando dispone de los inputs restringidos, reproducir el cálculo con la misma versión, configuración y evidencias.

Replicabilidad no significa distribución irrestricta de datos. El paquete separa software y evidencia pública/compartible de los inputs operativos sujetos a control institucional.

## 2. Dos niveles de replicación

### Nivel A — Verificación del entregable

No requiere inputs raw. Permite comprobar:

- SHA-256 del ZIP;
- estructura y miembros;
- manifest y checksums internos;
- resultados MA/DVC entregados;
- parámetros, metodología y fuentes declaradas;
- wheel, source archive, lockfile, requirements y SBOM;
- ausencia de rutas personales y datos brutos.

### Nivel B — Reejecución completa

Requiere:

- inputs operativos autorizados;
- mismo inventario SHA-256;
- Python 3.12 y `uv` compatible;
- código/commit o tag de cálculo;
- configuración capturada;
- calendario y referencias oficiales;
- capacidad de ejecutar el workflow mensual.

## 3. Paquete oficial

Nombre conceptual:

```text
MA_DVC__<contract_id>__<YYYYMM>__<run_id>.zip
```

Se entrega junto a:

```text
MA_DVC__...zip.sha256
```

El sidecar es externo porque incluir el hash del ZIP dentro del propio ZIP generaría una dependencia circular.

## 4. Contenido esperado

```text
LEEME.md
reporte/
datos/
validacion/
metadata/
config/
schemas/
software/
manifest/
```

Elementos relevantes:

| Ruta | Propósito |
|---|---|
| `reporte/*.xlsx` | informe oficial values-only |
| `datos/` | MA/DVC y agregados externos |
| `metadata/input_manifest.json` | inventario de inputs y SHA-256 |
| `metadata/expected_result.json` | resultado económico esperado |
| `metadata/source_identity.json` | identidad de corrida, publicación y schemas |
| `config/` | configuración capturada por la corrida |
| `schemas/` | contratos JSON aplicables |
| `software/*.whl` | distribución instalable |
| `software/source__*.zip` | fuente productiva asociada |
| `software/uv.lock` | resolución exacta de dependencias |
| `software/requirements.txt` | export portable de runtime |
| `software/sbom.spdx.json` | inventario de componentes |
| `manifest/package_manifest.json` | identidad y hashes del paquete |
| `manifest/CHECKSUMS.sha256` | checksums internos |

## 5. Contenido deliberadamente excluido

- `data/raw`;
- `inputs/monthly`;
- balances, CMg u otros inputs restringidos;
- `.git` y credenciales;
- `.venv` y caches;
- rutas personales;
- respaldos y evidencias locales;
- código legacy;
- archivos no declarados en el manifest.

El inventario de hashes permite verificar inputs obtenidos por un canal independiente.

## 6. Verificación del ZIP

Con la aplicación instalada:

```bat
ma-dvc verify "<paquete>.zip"
```

Verificación independiente en PowerShell:

```powershell
$expected = (Get-Content -LiteralPath '<paquete>.zip.sha256' -Raw).Split()[0]
$actual = (Get-FileHash -LiteralPath '<paquete>.zip' -Algorithm SHA256).Hash
if ($actual.ToLower() -ne $expected.ToLower()) { throw 'SHA-256 incorrecto' }
```

No extraiga ni use un paquete cuyo SHA no coincida.

## 7. Inspección manual

Después de extraer en una carpeta vacía:

1. revisar `manifest/package_manifest.json`;
2. comprobar `status = OFFICIAL`;
3. confirmar `contract_id`, `period` y `run_id`;
4. revisar commit del cálculo y del empaquetador;
5. comprobar `validation_summary.status = PASS`;
6. revisar `metadata/expected_result.json`;
7. abrir el Excel sin guardarlo;
8. confirmar que no existen rutas locales o datos raw.

## 8. Instalación desde el wheel

En una carpeta de trabajo autorizada:

```bat
py -3.12 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install "software\<wheel>.whl"
ma-dvc version
```

Para una reproducción estricta se recomienda usar `uv.lock` y el source archive, no resolver dependencias libremente desde Internet.

## 9. Reconstrucción del entorno con `uv`

1. extraer `software/source__*.zip`;
2. copiar `software/uv.lock` y `software/requirements.txt` si no están dentro del source archive;
3. usar Python 3.12;
4. ejecutar:

```bat
uv sync --locked
```

El tag de release debe corresponder a la identidad registrada en el paquete. Los paquetes pre-release se usan solo para aceptación interna.

## 10. Obtención de inputs restringidos

Los inputs se solicitan por el canal institucional autorizado. Para cada archivo recibido:

```powershell
(Get-FileHash -LiteralPath '<archivo>' -Algorithm SHA256).Hash
```

El hash debe coincidir con `metadata/input_manifest.json`. No se acepta “un archivo equivalente” si su SHA, período o fuente difieren.

## 11. Ubicación de inputs

La guía de operación define las rutas exactas. En términos generales:

```text
data/raw/<YYYYMM>/cmg/
data/raw/<YYYYMM>/balance/
inputs/monthly/<YYYYMM>/dvc/asignacion_dx/
inputs/semester/<semester>/dvc/
inputs/annual/<year>/dvc/
inputs/master/dvc/
inputs/reference/
```

Las rutas lógicas del manifest deben preservarse o mapearse de forma explícita antes de ejecutar.

## 12. Reejecución

```bat
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PERIOD=2026-06"
set "CONTRACT=licitacion_2025_02"

ma-dvc config check --contract %CONTRACT%
ma-dvc doctor %PERIOD% --contract %CONTRACT%
ma-dvc plan %PERIOD% --contract %CONTRACT%
ma-dvc run %PERIOD% --contract %CONTRACT%
```

La reproducción genera un `run_id` distinto. No se espera igualdad byte a byte en rutas de trazabilidad que incluyan ese ID; sí se exige igualdad económica y de inputs.

## 13. Comparación de resultados

### 13.1 MA

Comparar todas las columnas económicas y operacionales. `fuente_cmg` puede cambiar por la ruta de corrida, pero:

- el nombre del archivo fuente debe ser el mismo;
- el SHA-256 del CMg fuente debe coincidir;
- CMg, precio, PCi, MAi, banda y calendario deben ser iguales.

### 13.2 DVC

Se exige:

- `dvc_15min` igual dentro del contrato de datos;
- `dvc_horario` reconciliado con los intervalos;
- DVC mensual dentro de la tolerancia gobernada de 0.01 USD;
- horas y energía equivalente coherentes con el baseline/resultado esperado.

## 14. Reproducibilidad del paquete

Ejecutar dos veces `ma-dvc package` sobre la misma publicación y configuración debe producir el mismo `archive_sha256`.

La reproducibilidad depende de:

- timestamps canónicos dentro de contenedores ZIP;
- orden estable de miembros;
- JSON determinista;
- wheel normalizado;
- source archive estable;
- ausencia de rutas/archivos temporales;
- misma publicación vigente.

## 15. Diferencias legítimas y no legítimas

### Legítimas

- `run_id` y timestamps de una nueva ejecución;
- ruta relativa de un input dentro de otro workspace;
- commit del empaquetador cuando el cálculo publicado es el mismo y el manifest distingue ambos.

### No legítimas

- cambio de CMg, CPI, FR, pérdidas o modulación sin antecedente;
- diferencia de MAi o DVC fuera de tolerancia;
- menor cardinalidad temporal;
- schema diferente sin migración;
- input con hash distinto;
- archivo no declarado dentro del ZIP;
- ruta local, secreto o raw filtrado.

## 16. Limitaciones

- El software reproduce la metodología configurada; no reemplaza una decisión regulatoria.
- La replicación solo es completa si los inputs autorizados coinciden por hash.
- El informe Excel no recalcula resultados.
- La exactitud económica no implica que el destinatario tenga autorización para redistribuir los datos.
- El soporte y la distribución se rigen por [NOTICE.md](../NOTICE.md) y [SECURITY.md](../SECURITY.md).

## 17. Evidencia que debe conservar el replicador

- ZIP y sidecar originales;
- hash del ZIP;
- source/wheel utilizados;
- versión de Python y `uv`;
- hashes de todos los inputs;
- salida de `config check`, `doctor`, `plan`, `run`, `verify` y `validate run`;
- `run_id` nuevo;
- comparación económica;
- cualquier diferencia explicada y aprobada.
