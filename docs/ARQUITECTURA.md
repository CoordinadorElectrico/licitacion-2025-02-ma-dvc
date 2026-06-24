# Arquitectura técnica — Licitación 2025/02 MA/DVC

Este documento describe la arquitectura lógica del repositorio `licitacion-2025-02-ma-dvc`, utilizado para procesar mensualmente el Mecanismo Especial de Ajuste de Precios, MA, y la Diferencia de Valorización del Contrato, DVC, de la Licitación 2025/02.

El objetivo principal de la arquitectura es separar con claridad código, configuración, insumos, datos intermedios, reportes y validaciones, manteniendo trazabilidad completa por período de cálculo.

---

## 1. Principio arquitectónico

El sistema se organiza como un pipeline auditable por etapas.

Cada etapa debe:

1. leer insumos explícitos;
2. generar salidas técnicas verificables;
3. escribir un resumen JSON;
4. escribir un manifest de ejecución;
5. mantener la granularidad definida por la metodología;
6. evitar transformaciones implícitas no documentadas.

La regla metodológica principal para la versión `v0.2.0` es:

```text
CMg 15min
→ MAi 15min
→ Retiros asignados 15min
→ Energía en punto de compra 15min
→ Energía equivalente 15min
→ DVC 15min
→ DVC horario consolidado
→ DVC mensual
```

La consolidación horaria es posterior a la valorización. No es la granularidad base del cálculo económico.

---

## 2. Capas del sistema

El repositorio se divide en cinco capas principales.

### 2.1 Configuración

Ubicación:

```text
config/
```

Contiene los parámetros de operación de cada bloque:

```text
calculation_methodology.json
cmg_extract.json
dvc_extract_retiros.json
dvc_transform_retiros.json
dvc_pto_compra.json
dvc_report_excel.json
```

La configuración debe contener rutas, nombres esperados de archivos, plantillas de salida, delimitadores y parámetros de metodología.

La configuración se versiona en Git.

---

### 2.2 Código fuente

Ubicación:

```text
src/licitacion_2025_02/
```

Subcarpetas principales:

```text
pipelines/
steps/
validation/
```

Uso:

- `pipelines/`: orquestadores de alto nivel.
- `steps/`: scripts atómicos de transformación.
- `validation/`: herramientas de comparación, auditoría y control metodológico.

Cada script debe poder ejecutarse desde consola con `--periodo YYYY-MM`.

---

### 2.3 Insumos

Ubicación:

```text
inputs/
```

Se dividen según estabilidad temporal:

```text
inputs/master/
inputs/annual/
inputs/semester/
inputs/monthly/
```

Criterio:

- `master`: maestros estructurales relativamente estables.
- `annual`: insumos anuales.
- `semester`: insumos semestrales.
- `monthly`: insumos operativos mensuales.

Los insumos mensuales no se versionan.

---

### 2.4 Datos de proceso

Ubicación:

```text
data/
```

Subcarpetas:

```text
data/raw/
data/staging/
data/processed/
```

Uso:

- `raw`: datos fuente recibidos para el período.
- `staging`: normalizaciones intermedias de referencia.
- `processed`: salidas técnicas intermedias listas para alimentar etapas posteriores.

Estas carpetas no se versionan, salvo archivos `.gitkeep`.

---

### 2.5 Reportes

Ubicación:

```text
reports/
```

Subcarpetas principales:

```text
reports/ma/
reports/dvc/
reports/validation/
```

Uso:

- `reports/ma/YYYYMM/`: reporte MA y manifest.
- `reports/dvc/YYYYMM/`: reporte DVC, CSV técnicos y manifest.
- `reports/validation/YYYYMM/`: comparación metodológica antes/después.

Los reportes mensuales generados no se versionan.

---

## 3. Arquitectura MA

El bloque MA calcula el ajuste por zona a partir de costos marginales quinceminutales.

### 3.1 Flujo productivo

```text
extraer_cmg_barras.py
→ calcular_mai_15min.py
→ generar_reporte_ma_excel.py
```

### 3.2 Insumos principales

```text
data/raw/YYYYMM/cmg/cmgYYMM_15min_formateado.csv
templates/ma/MA_Licitacion2025_02_template.xlsx
config/cmg_extract.json
config/calculation_methodology.json
```

### 3.3 Salidas principales

```text
data/processed/YYYYMM/ma/15min/
data/processed/YYYYMM/ma/mai_15min/
reports/ma/YYYYMM/
```

### 3.4 Scripts legacy MA

```text
agregar_cmg_a_horario.py
```

Este script se conserva solo para reproducir o comparar la línea base horaria. No debe alimentar el cálculo productivo `v0.2.0`.

---

## 4. Arquitectura DVC

El bloque DVC valoriza la energía equivalente contractual con MAi quinceminutal.

### 4.1 Flujo productivo

```text
extraer_retiros_licitacion_15min.py
→ calcular_factores_asignacion_dx.py
→ construir_retiros_asignados_15min.py
→ normalizar_tablas_fr_semestrales.py
→ extraer_factor_perdidas_mensual.py
→ construir_energia_punto_compra_15min.py
→ generar_reporte_dvc_excel.py
```

### 4.2 Insumos principales

```text
data/raw/YYYYMM/balance/
inputs/master/dvc/
inputs/monthly/YYYYMM/dvc/asignacion_dx/
inputs/monthly/YYYYMM/dvc/modulacion/
inputs/semester/YYYYS#/dvc/
inputs/annual/YYYY/dvc/
```

### 4.3 Salidas principales

```text
data/processed/YYYYMM/dvc/retiros/
data/processed/YYYYMM/dvc/asignacion/
data/processed/YYYYMM/dvc/retiros_asignados_15min/
data/staging/YYYYMM/dvc/reference/
data/processed/YYYYMM/dvc/pto_compra_15min/
reports/dvc/YYYYMM/
```

### 4.4 Scripts legacy DVC

```text
construir_retiros_asignados_1h.py
construir_energia_punto_compra_1h.py
```

Estos scripts se conservan para trazabilidad y comparación contra `v0.1.0`. No deben alimentar la metodología productiva nueva.

---

## 5. Convención de granularidad

La granularidad productiva es `15min`.

La salida `dvc_horario__YYYYMM.csv` existe por continuidad operativa, pero su semántica cambió:

```text
Antes:
DVC horario calculado directamente sobre energía horaria.

Ahora:
DVC horario consolidado como suma de valorizaciones 15min.
```

El manifest del reporte DVC debe declarar:

```text
metodologia_calculo = 15min_valoriza_luego_agrega
granularidad_fuente = 15min
granularidad_calculo = 15min
granularidad_reporte = 1h
```

---

## 6. Convención de signo

La energía en punto de compra se mantiene en kWh con el signo proveniente del balance.

La conversión para DVC se centraliza en la valorización:

```text
energia_eq_mwh = energia_pto_compra_kwh * (fm_k / fm_po_zona) / -1000
```

Esta convención no debe quedar escondida en fórmulas Excel.

---

## 7. Manifests

Cada manifest debe informar, como mínimo:

```text
created_at_utc
methodology
inputs
outputs
schema
metrics
validations, si corresponde
```

Los manifests son parte de la trazabilidad operativa y metodológica. Ante diferencias relevantes, se deben revisar antes de revisar manualmente el Excel.

---

## 8. Comparación metodológica

La herramienta formal de comparación se encuentra en:

```text
src/licitacion_2025_02/validation/comparar_metodologias_ma_dvc.py
```

Su función es comparar una línea base `v0.1.0` contra la metodología quinceminutal actual.

Entradas conceptuales:

```bat
python src\licitacion_2025_02\validation\comparar_metodologias_ma_dvc.py --periodo 2026-02 --baseline _comparaciones\baseline_v0.1.0 --actual .
```

Salidas:

```text
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM.xlsx
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM.csv
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM__resumen.json
reports/validation/YYYYMM/diagnostico_bandas_intrahora__YYYYMM.csv
```

---

## 9. Política de versionamiento

Se versiona:

```text
src/
config/
docs/
templates/
inputs/master/
inputs/annual/
inputs/semester/
requirements.txt
pyproject.toml
README.md
.gitignore
.gitattributes
```

No se versiona:

```text
.venv/
data/raw/
data/staging/
data/processed/
reports/
inputs/monthly/
_comparaciones/
_runs/
__pycache__/
```

---

## 10. Criterio de cierre mensual

Una corrida mensual se considera técnicamente cerrada cuando existen y fueron revisados:

```text
reports/ma/YYYYMM/MA_Licitacion2025_02__YYMM.xlsx
reports/ma/YYYYMM/MA_Licitacion2025_02__YYMM__manifest.json

reports/dvc/YYYYMM/DVC_Licitacion2025_02__YYYYMM.xlsx
reports/dvc/YYYYMM/dvc_15min__YYYYMM.csv
reports/dvc/YYYYMM/dvc_horario__YYYYMM.csv
reports/dvc/YYYYMM/dvc_resumen__YYYYMM.json
reports/dvc/YYYYMM/DVC_Licitacion2025_02__YYYYMM__manifest.json
```

Si existe baseline comparable, también debe generarse:

```text
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM.xlsx
```