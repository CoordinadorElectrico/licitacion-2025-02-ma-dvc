# Arquitectura técnica — Licitación 2025/02 MA/DVC

Este documento describe la arquitectura lógica del repositorio `licitacion-2025-02-ma-dvc`, utilizado para procesar mensualmente el Mecanismo Especial de Ajuste de Precios, MA, y la Diferencia de Valorización del Contrato, DVC, de la Licitación 2025/02.

El objetivo principal de la arquitectura es separar con claridad código, configuración, insumos, datos intermedios, reportes y validaciones, manteniendo trazabilidad completa por período de cálculo y preservando el calendario operacional de los insumos.

---

## 1. Principio arquitectónico

El sistema se organiza como un pipeline auditable por etapas.

Cada etapa debe:

1. leer insumos explícitos;
2. generar salidas técnicas verificables;
3. escribir resumen JSON;
4. escribir manifest de ejecución;
5. mantener la granularidad definida por la metodología;
6. preservar calendario operacional;
7. evitar transformaciones implícitas no documentadas;
8. no usar timestamps calendario como claves primarias de cálculo.

La regla metodológica principal para `v0.3.0` es:

```text
CMg 15min
→ MAi 15min
→ Retiros asignados 15min
→ Energía en punto de compra 15min
→ Energía equivalente 15min
→ DVC 15min
→ DVC horario operacional consolidado
→ DVC mensual
````

La consolidación horaria es posterior a la valorización. No es la granularidad base del cálculo económico.

---

## 2. Calendario operacional

La versión `v0.3.0` introduce el calendario operacional como eje técnico del cálculo.

La clave primaria de intervalo es:

```text
intervalo_operacional = fecha_operacional + hora_operacional + cuarto_hora
```

Representada como:

```text
{yyyymmdd}_{hora_operacional_02d}_{cuarto_hora}
```

Ejemplo:

```text
20260404_25_1
```

Campos obligatorios o recomendados en salidas productivas:

```text
fecha_operacional
hora_operacional
hora_mes_operacional
cuarto_hora
intervalo_operacional
timestamp_referencia
timestamp_referencia_ambigua
```

Campos de compatibilidad:

```text
fecha
hora
timestamp_intervalo
```

Los campos de compatibilidad no deben gobernar cruces, deduplicaciones ni agregaciones en meses con cambio de hora.

---

## 3. Política de timestamp

`timestamp_intervalo` y `timestamp_referencia` son campos auxiliares. Sirven para lectura humana, revisión de reportes y compatibilidad con salidas históricas.

No son claves primarias.

La regla arquitectónica es:

```text
No cruzar MAi, energía ni DVC por timestamp_intervalo.
No consolidar DVC por fecha_hora calendario.
No deduplicar intervalos por timestamp calendario.
```

Toda etapa que cruce información quinceminutal debe usar:

```text
zona + intervalo_operacional
```

Toda etapa que consolide información horaria debe usar:

```text
fecha_operacional + hora_operacional
```

---

## 4. Cambio de hora

El sistema soporta días operacionales de 23, 24 o 25 horas.

Para 2026:

```text
2026-04-04: día de 25 horas operacionales.
2026-09-06: día de 23 horas operacionales.
```

En abril, la hora 25 no debe colapsar contra el día siguiente.

Ejemplo de intervalos distintos:

```text
20260404_25_1
20260405_01_1
```

En septiembre, la hora faltante no debe generarse sintéticamente.

La cantidad de filas del DVC horario depende del calendario operacional observado:

```text
Mes normal de 31 días: 744 filas.
Mes normal de 30 días: 720 filas.
Febrero 2026: 672 filas.
Abril 2026: 721 filas.
Septiembre 2026: 719 filas.
```

---

## 5. Capas del sistema

El repositorio se divide en cinco capas principales.

### 5.1 Configuración

Ubicación:

```text
config/
```

Archivos principales:

```text
calculation_methodology.json
calendario_operacional.json
cmg_extract.json
dvc_extract_retiros.json
dvc_transform_retiros.json
dvc_pto_compra.json
dvc_report_excel.json
```

La configuración contiene rutas, nombres esperados de archivos, plantillas de salida, delimitadores, parámetros metodológicos y perfiles de calendario operacional.

Se versiona en Git.

---

### 5.2 Código fuente

Ubicación:

```text
src/licitacion_2025_02/
```

Subcarpetas principales:

```text
pipelines/
steps/
utils/
validation/
```

Uso:

* `pipelines/`: orquestadores de alto nivel.
* `steps/`: scripts atómicos de transformación.
* `utils/`: utilidades transversales.
* `validation/`: herramientas de comparación, auditoría y control metodológico.

Cada script productivo debe poder ejecutarse desde consola con:

```bat
--periodo YYYY-MM
```

---

### 5.3 Insumos

Ubicación:

```text
inputs/
```

Clasificación:

```text
inputs/master/
inputs/annual/
inputs/semester/
inputs/monthly/
```

Criterio:

* `master`: maestros estructurales relativamente estables.
* `annual`: insumos anuales.
* `semester`: insumos semestrales.
* `monthly`: insumos operativos mensuales.

Los insumos mensuales no se versionan.

---

### 5.4 Datos de proceso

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

* `raw`: datos fuente recibidos para el período.
* `staging`: normalizaciones intermedias de referencia.
* `processed`: salidas técnicas intermedias listas para alimentar etapas posteriores.

Estas carpetas no se versionan, salvo archivos de estructura como `.gitkeep`.

---

### 5.5 Reportes

Ubicación:

```text
reports/
```

Subcarpetas:

```text
reports/ma/
reports/dvc/
reports/validation/
```

Uso:

* `reports/ma/YYYYMM/`: reporte MA y manifest.
* `reports/dvc/YYYYMM/`: reporte DVC, CSV técnicos y manifest.
* `reports/validation/YYYYMM/`: comparación metodológica antes/después.

Los reportes mensuales generados no se versionan.

---

## 6. Arquitectura MA

El bloque MA calcula el ajuste por zona a partir de costos marginales quinceminutales.

### 6.1 Flujo productivo

```text
extraer_cmg_barras.py
→ calcular_mai_15min.py
→ generar_reporte_ma_excel.py
```

### 6.2 Insumos principales

```text
data/raw/YYYYMM/cmg/cmgYYMM_15min_formateado.csv
templates/ma/MA_Licitacion2025_02_template.xlsx
config/cmg_extract.json
config/calculation_methodology.json
config/calendario_operacional.json
```

### 6.3 Salidas principales

```text
data/processed/YYYYMM/ma/15min/
data/processed/YYYYMM/ma/mai_15min/
reports/ma/YYYYMM/
```

### 6.4 Regla operacional

Las salidas MAi deben exponer:

```text
fecha_operacional
hora_operacional
hora_mes_operacional
cuarto_hora
intervalo_operacional
```

La clave `intervalo_operacional` permite cruzar MAi con energía equivalente sin depender de timestamps.

### 6.5 Scripts legacy MA

```text
agregar_cmg_a_horario.py
```

Este script se conserva solo para reproducir o comparar la línea base horaria. No debe alimentar el cálculo productivo `v0.3.0`.

---

## 7. Arquitectura DVC

El bloque DVC valoriza la energía equivalente contractual con MAi quinceminutal.

### 7.1 Flujo productivo

```text
extraer_retiros_licitacion_15min.py
→ calcular_factores_asignacion_dx.py
→ construir_retiros_asignados_15min.py
→ normalizar_tablas_fr_semestrales.py
→ extraer_factor_perdidas_mensual.py
→ construir_energia_punto_compra_15min.py
→ generar_reporte_dvc_excel.py
```

### 7.2 Insumos principales

```text
data/raw/YYYYMM/balance/
inputs/master/dvc/
inputs/monthly/YYYYMM/dvc/asignacion_dx/
inputs/monthly/YYYYMM/dvc/modulacion/
inputs/semester/YYYYS#/dvc/
inputs/annual/YYYY/dvc/
config/calendario_operacional.json
```

### 7.3 Salidas principales

```text
data/processed/YYYYMM/dvc/retiros/
data/processed/YYYYMM/dvc/asignacion/
data/processed/YYYYMM/dvc/retiros_asignados_15min/
data/staging/YYYYMM/dvc/reference/
data/processed/YYYYMM/dvc/pto_compra_15min/
reports/dvc/YYYYMM/
```

### 7.4 Regla de cruce DVC

El cruce entre MAi y energía equivalente debe ser:

```text
zona + intervalo_operacional
```

No debe ser:

```text
zona + timestamp_intervalo
zona + fecha_hora calendario
zona + hora correlativa fija
```

### 7.5 Scripts legacy DVC

```text
construir_retiros_asignados_1h.py
construir_energia_punto_compra_1h.py
```

Se conservan para trazabilidad y comparación contra `v0.1.0`. No deben alimentar la metodología productiva.

---

## 8. Convención de granularidad

La granularidad productiva es `15min`.

La salida `dvc_horario__YYYYMM.csv` existe por continuidad operativa, pero su semántica es:

```text
DVC horario operacional = suma de DVC 15min valorizado previamente.
```

El manifest del reporte DVC debe declarar:

```text
metodologia_calculo = 15min_valoriza_luego_agrega
granularidad_fuente = 15min
granularidad_calculo = 15min
granularidad_reporte = 1h_operacional
primary_interval_key = intervalo_operacional
timestamp_is_primary_key = false
```

---

## 9. Convención de signo

La energía en punto de compra se mantiene en kWh con el signo proveniente del balance.

La conversión para DVC se centraliza en la valorización:

```text
energia_eq_mwh = energia_pto_compra_kwh * (fm_k / fm_po_zona) / -1000
```

Esta convención no debe quedar escondida en fórmulas Excel.

---

## 10. Manifests

Cada manifest debe informar, como mínimo:

```text
created_at_utc
methodology
inputs
outputs
schema
metrics
operational_calendar
validations
```

Para `v0.3.0`, los manifests deben incluir:

```text
primary_interval_key
timestamp_policy
operational_hour_count
15min_interval_count
day_hour_distribution
missing_quarter_count
duplicate_interval_count
dst_event_if_applicable
```

Los manifests son parte de la trazabilidad operativa y metodológica. Ante diferencias relevantes, deben revisarse antes del Excel.

---

## 11. Comparación metodológica

La herramienta formal de comparación se encuentra en:

```text
src/licitacion_2025_02/validation/comparar_metodologias_ma_dvc.py
```

Su función es comparar una línea base `v0.1.0` contra la metodología actual `v0.3.0`.

Ejemplo:

```bat
python src\licitacion_2025_02\validation\comparar_metodologias_ma_dvc.py --periodo 2026-02 --baseline _comparaciones\baseline_v0.1.0 --actual .
```

La comparación debe alinear por:

```text
fecha_operacional + hora_operacional
```

No debe asumir 24 horas por día ni 720 horas por mes.

Salidas:

```text
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM.xlsx
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM.csv
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM__resumen.json
reports/validation/YYYYMM/diagnostico_bandas_intrahora__YYYYMM.csv
reports/validation/YYYYMM/diagnostico_calendario_operacional__YYYYMM.csv
```

---

## 12. Política de versionamiento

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

## 13. Criterio de cierre mensual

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

Además, para meses con cambio de hora debe verificarse:

```text
Abril: dvc_horario con 721 filas y día con 25 horas.
Septiembre: dvc_horario con 719 filas y día con 23 horas.
```

Si existe baseline comparable, también debe generarse:

```text
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM.xlsx
```
