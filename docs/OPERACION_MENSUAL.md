# Operación mensual

## Licitación de Suministro 2025/02 — MA y DVC

Esta guía describe la operación vigente durante el desarrollo de `v0.4.0`. La futura Fase 8 reunirá estas etapas bajo un único comando `ma-dvc run`.

## 1. Preparación

Desde CMD de Windows:

```bat
cd /d "C:\Trabajo\licitacion-2025-02-ma-dvc"
call ".venv\Scripts\activate.bat"

git status
ma-dvc version
ma-dvc config check
```

La corrida productiva debe comenzar desde un commit identificado y un working tree limpio.

## 2. Período

Formato recomendado:

```text
YYYY-MM
```

Ejemplo:

```text
2026-06
```

Las carpetas de proceso utilizan `YYYYMM` y algunos archivos MA conservan `YYMM` por continuidad de nombre.

## 3. Insumos mínimos

Para `2026-06`:

```text
data/raw/202606/cmg/cmg2606_15min_formateado.csv

data/raw/202606/balance/
├── Medidas_Valorizadas_15min_Norte Distribución.csv
└── Medidas_Valorizadas_15min_Sur Distribución.csv

inputs/monthly/202606/dvc/asignacion_dx/Asignacion DX 2606Def.csv
```

Referencias controladas:

```text
config/contracts/licitacion_2025_02.toml
config/calendar/exceptions.toml
config/references/cpi.toml
config/references/modulation.toml
inputs/reference/cpi/cpi_cne.csv
inputs/reference/modulation/
inputs/annual/2026/dvc/
inputs/semester/2026S1/dvc/
inputs/master/dvc/
```

La modulación se selecciona por vigencia; no se copia mensualmente.

## 4. Verificaciones previas

Antes de calcular:

```bat
ma-dvc config check
python tools\schemas\generate_artifact_schemas.py --check
```

Revisar que:

```text
no existan controles FAIL;
la ventana CPI del período esté completa;
el calendario cubra el mes;
la asignación DX corresponda al período;
los factores de pérdidas tengan versión vigente;
los insumos semestrales correspondan al semestre.
```

## 5. Ejecución MA

```bat
python src\licitacion_2025_02\pipelines\procesar_cmg_pipeline.py --periodo 2026-06
```

El flujo productivo MA ejecuta:

```text
extraer CMg 15min
→ calcular PrecioEnergía, PCi y MAi en Python
→ generar reporte Excel desde resultados Python
```

Salidas principales:

```text
data/processed/202606/ma/15min/
data/processed/202606/ma/mai_15min/
reports/ma/202606/
```

El cálculo no requiere Microsoft Excel. La plantilla se utiliza para el reporte.

## 6. Ejecución DVC

Ejecutar en este orden:

```bat
python src\licitacion_2025_02\steps\extraer_retiros_licitacion_15min.py --periodo 2026-06
python src\licitacion_2025_02\steps\calcular_factores_asignacion_dx.py --periodo 2026-06
python src\licitacion_2025_02\steps\construir_retiros_asignados_15min.py --periodo 2026-06
python src\licitacion_2025_02\steps\normalizar_tablas_fr_semestrales.py --periodo 2026-06
python src\licitacion_2025_02\steps\extraer_factor_perdidas_mensual.py --periodo 2026-06
python src\licitacion_2025_02\steps\construir_energia_punto_compra_15min.py --periodo 2026-06
python src\licitacion_2025_02\steps\generar_reporte_dvc_excel.py --periodo 2026-06
```

Las etapas utilizan el perfil contractual por defecto:

```text
config/contracts/licitacion_2025_02.toml
```

Los pasos que consumen convenciones contractuales admiten `--contract-config` para pruebas o perfiles alternativos compatibles.

## 7. Salidas principales

```text
data/processed/202606/dvc/retiros/
data/processed/202606/dvc/asignacion/
data/processed/202606/dvc/retiros_asignados_15min/
data/staging/202606/dvc/reference/
data/processed/202606/dvc/pto_compra_15min/
reports/dvc/202606/
```

Resultados finales:

```text
reports/dvc/202606/DVC_Licitacion2025_02__202606.xlsx
reports/dvc/202606/dvc_15min__202606.csv
reports/dvc/202606/dvc_horario__202606.csv
reports/dvc/202606/dvc_resumen__202606.json
reports/dvc/202606/DVC_Licitacion2025_02__202606__manifest.json
```

## 8. Controles mínimos

Validar:

```text
cantidad de intervalos MA por zona;
cantidad de horas operacionales;
ausencia de duplicados por clave canónica;
barras sin FR;
barras sin modulación;
factores de pérdidas disponibles;
DVC = Eeq × MAi por intervalo;
DVC horario = suma de DVC intervalar;
DVC total = DVC Z2 + DVC Z3.
```

Horas esperadas de referencia:

```text
enero 2026       744
febrero 2026     672
marzo 2026       744
abril 2026       721
mayo 2026        744
junio 2026       720
septiembre 2026  719
```

## 9. Paridad del motor DVC

La refactorización se verifica sin modificar resultados oficiales:

```bat
python tools\validation\validate_dvc_parity_2026s1.py --period 2026-06 --output-dir "_runs\fase7_paridad_dvc"
```

El resultado debe ser `PASS`. Esta herramienta compara el motor modular contra resultados previamente aprobados; no forma parte de la liquidación mensual.

## 10. Exportación de layout v0.3

La salida productiva principal es schema v2. La exportación se utiliza solo cuando un consumidor necesita el layout anterior:

```bat
ma-dvc export 2026-06 --schema v0.3
```

Debe ejecutarse únicamente después de una corrida completa cuyos artefactos fuente sean v2. No recalcula MA ni DVC.

## 11. Excel

La plantilla MA conserva:

```text
diseño institucional;
hojas de presentación;
gréticos y formato;
control opcional de paridad.
```

No conserva la autoridad sobre:

```text
CPI productivo;
parámetros contractuales;
PrecioEnergía;
PCi;
MAi;
DVC.
```

La fuente de verdad es la configuración tipada y el motor Python.

## 12. Aprobación técnica

Un período es aprobable cuando:

```text
la ejecución termina sin errores críticos;
los schemas son válidos;
los manifests corresponden al período;
los controles de calendario pasan;
las conciliaciones económicas pasan;
los archivos Excel y CSV finales existen;
las incidencias están explicadas;
el responsable técnico aprueba el resultado.
```

## 13. Git

No se versionan corridas mensuales:

```text
data/raw/
data/staging/
data/processed/
reports/
inputs/monthly/
_runs/
exports/
```

Después de operar:

```bat
git status
```

Una corrida no debe ensuciar el repositorio.
