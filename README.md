# Licitación 2025/02 — MA y DVC

Automatización técnica para el procesamiento mensual del **Mecanismo Especial de Ajuste de Precios (MA)** y la **Diferencia de Valorización del Contrato (DVC)** asociados a la Licitación 2025/02.

El repositorio implementa un flujo auditable para procesar costos marginales, retiros regulados, asignación DX, factores de referenciación, pérdidas zonales, modulación por punto de compra, valorización DVC, reportes Excel y comparación metodológica.

> Repositorio privado de uso interno del Coordinador Eléctrico Nacional.

---

## 1. Propósito

Este proyecto permite ejecutar y auditar mensualmente el cálculo MA/DVC de la Licitación 2025/02 bajo una metodología reproducible, trazable y separada por etapas.

El sistema está diseñado para:

- procesar CMg quinceminutales;
- calcular MAi por zona;
- construir energía equivalente contractual;
- valorizar DVC a granularidad quinceminutal;
- consolidar resultados horarios y mensuales;
- generar reportes Excel y CSV técnicos;
- generar manifests y resúmenes JSON;
- comparar resultados contra una línea base metodológica legacy.

---

## 2. Decisión metodológica principal

La versión objetivo `v0.2.0` adopta una regla central:

```text
valorizar primero a 15 minutos y agregar después
```

La línea base inicial `v0.1.0` usaba una aproximación horaria:

```text
CMg 15min
→ CMg horario promedio
→ MA horario
→ DVC horario
→ DVC mensual
```

La metodología objetivo es:

```text
CMg 15min
→ MAi 15min
→ Energía punto compra 15min
→ Energía equivalente 15min
→ DVC 15min
→ DVC horario consolidado
→ DVC mensual
```

La diferencia es importante porque el MA no es una función lineal del CMg. Por lo tanto:

```text
MA(promedio(CMg_15min)) ≠ promedio(MA(CMg_15min))
```

La salida `dvc_horario__YYYYMM.csv` se conserva por continuidad operativa, pero bajo la metodología nueva representa una **consolidación posterior de valorizaciones quinceminutales**, no un cálculo horario directo.

---

## 3. Documentación principal

```text
docs/ARQUITECTURA.md
docs/OPERACION_MENSUAL.md
docs/POLITICA_DATOS.md
docs/NOTA_METODOLOGICA_GRANULARIDAD_15MIN.md
docs/COMPARACION_METODOLOGIAS.md
```

Lectura recomendada:

1. `docs/OPERACION_MENSUAL.md` para ejecutar una corrida mensual.
2. `docs/ARQUITECTURA.md` para entender la estructura técnica.
3. `docs/POLITICA_DATOS.md` para saber qué se versiona y qué no.
4. `docs/NOTA_METODOLOGICA_GRANULARIDAD_15MIN.md` para la justificación metodológica.
5. `docs/COMPARACION_METODOLOGIAS.md` para la comparación legacy versus 15min.

---

## 4. Estructura del repositorio

```text
.
├── config
│   ├── calculation_methodology.json
│   ├── cmg_extract.json
│   ├── dvc_extract_retiros.json
│   ├── dvc_transform_retiros.json
│   ├── dvc_pto_compra.json
│   └── dvc_report_excel.json
│
├── data
│   ├── raw
│   ├── staging
│   └── processed
│
├── docs
│   ├── ARQUITECTURA.md
│   ├── OPERACION_MENSUAL.md
│   ├── POLITICA_DATOS.md
│   ├── NOTA_METODOLOGICA_GRANULARIDAD_15MIN.md
│   └── COMPARACION_METODOLOGIAS.md
│
├── inputs
│   ├── master
│   ├── annual
│   ├── semester
│   └── monthly
│
├── reports
│   ├── ma
│   ├── dvc
│   └── validation
│
├── src
│   └── licitacion_2025_02
│       ├── pipelines
│       ├── steps
│       └── validation
│
├── templates
│   └── ma
│
├── README.md
├── requirements.txt
├── pyproject.toml
├── .gitignore
└── .gitattributes
```

---

## 5. Requisitos técnicos

- Python 3.12 o superior.
- Git.
- Microsoft Excel para revisión de reportes.
- Acceso al repositorio privado.
- Dependencias Python instaladas desde `requirements.txt`.

Instalación recomendada:

```bat
cd /d "C:\Trabajo\licitacion-2025-02-ma-dvc"

python -m venv .venv
.venv\Scripts\activate

python -m pip install --upgrade pip
pip install -r requirements.txt
```

Verificación:

```bat
python --version
python -c "import openpyxl; print(openpyxl.__version__)"
```

---

## 6. Configuración

Los scripts leen su configuración desde:

```text
config/
```

Archivos principales:

```text
calculation_methodology.json
cmg_extract.json
dvc_extract_retiros.json
dvc_transform_retiros.json
dvc_pto_compra.json
dvc_report_excel.json
```

Validación de JSON:

```bat
python -m json.tool config\calculation_methodology.json > nul
python -m json.tool config\cmg_extract.json > nul
python -m json.tool config\dvc_extract_retiros.json > nul
python -m json.tool config\dvc_transform_retiros.json > nul
python -m json.tool config\dvc_pto_compra.json > nul
python -m json.tool config\dvc_report_excel.json > nul
```

---

## 7. Insumos

### 7.1 Insumos master

```text
inputs/master/dvc/propietarios_objetivo_licitacion_2025_02.csv
```

Define:

- propietarios o grupos balance objetivo;
- zona contractual;
- método de asignación.

---

### 7.2 Insumos anuales

```text
inputs/annual/YYYY/dvc/perdidas_zonales/
inputs/annual/YYYY/dvc/restricciones_cge/
```

Ejemplo:

```text
inputs/annual/2026/dvc/perdidas_zonales/2026-ART-Perdidas Zonales.xlsx
inputs/annual/2026/dvc/restricciones_cge/restricciones_puntos_compra_cge__2026.csv
```

---

### 7.3 Insumos semestrales

```text
inputs/semester/YYYYS#/dvc/
```

Ejemplo:

```text
inputs/semester/2026S1/dvc/factores_referenciacion/
inputs/semester/2026S1/dvc/diccionario_barras_retiro/
inputs/semester/2026S1/dvc/puntos_compra/
```

---

### 7.4 Insumos mensuales

```text
inputs/monthly/YYYYMM/dvc/asignacion_dx/
inputs/monthly/YYYYMM/dvc/modulacion/
```

Ejemplo:

```text
inputs/monthly/202602/dvc/asignacion_dx/Asignacion DX 2602Def.csv
inputs/monthly/202602/dvc/modulacion/modulacion_puntos_compra__202602.csv
```

Los insumos mensuales no se versionan.

---

### 7.5 Archivos fuente mensuales

```text
data/raw/YYYYMM/cmg/
data/raw/YYYYMM/balance/
```

Ejemplo:

```text
data/raw/202602/cmg/cmg2602_15min_formateado.csv
data/raw/202602/balance/Medidas_Valorizadas_15min_Norte Distribución.csv
data/raw/202602/balance/Medidas_Valorizadas_15min_Sur Distribución.csv
```

---

## 8. Flujo mensual productivo

El flujo productivo `v0.2.0` es:

```text
1. Verificar insumos CMg 15min.
2. Verificar plantilla MA e índices.
3. Ejecutar MA quinceminutal.
4. Verificar MAi 15min.
5. Verificar balances valorizados.
6. Ejecutar extracción retiros 15min.
7. Calcular asignación DX.
8. Construir retiros asignados 15min.
9. Normalizar FR.
10. Extraer pérdidas mensuales.
11. Construir energía punto compra 15min.
12. Generar DVC quinceminutal y horario consolidado.
13. Ejecutar comparación metodológica.
14. Revisar manifests.
15. Aprobar reporte.
```

---

## 9. Ejecución MA

Ejecutar:

```bat
python src\licitacion_2025_02\pipelines\procesar_cmg_pipeline.py --periodo 2026-02
```

Salidas esperadas:

```text
data/processed/202602/ma/15min/
data/processed/202602/ma/mai_15min/
reports/ma/202602/
```

Archivos técnicos clave:

```text
data/processed/202602/ma/mai_15min/mai_15min__z2__202602.csv
data/processed/202602/ma/mai_15min/mai_15min__z3__202602.csv
```

Reporte:

```text
reports/ma/202602/MA_Licitacion2025_02__2602.xlsx
```

---

## 10. Ejecución DVC

Ejecutar por etapas.

### 10.1 Extraer retiros 15min

```bat
python src\licitacion_2025_02\steps\extraer_retiros_licitacion_15min.py --periodo 2026-02
```

### 10.2 Calcular factores de asignación DX

```bat
python src\licitacion_2025_02\steps\calcular_factores_asignacion_dx.py --periodo 2026-02
```

### 10.3 Construir retiros asignados 15min

```bat
python src\licitacion_2025_02\steps\construir_retiros_asignados_15min.py --periodo 2026-02
```

### 10.4 Normalizar FR semestrales

```bat
python src\licitacion_2025_02\steps\normalizar_tablas_fr_semestrales.py --periodo 2026-02
```

### 10.5 Extraer pérdidas mensuales

```bat
python src\licitacion_2025_02\steps\extraer_factor_perdidas_mensual.py --periodo 2026-02
```

### 10.6 Construir energía en punto de compra 15min

```bat
python src\licitacion_2025_02\steps\construir_energia_punto_compra_15min.py --periodo 2026-02
```

### 10.7 Generar reporte DVC

```bat
python src\licitacion_2025_02\steps\generar_reporte_dvc_excel.py --periodo 2026-02
```

Salidas esperadas:

```text
reports/dvc/202602/DVC_Licitacion2025_02__202602.xlsx
reports/dvc/202602/dvc_15min__202602.csv
reports/dvc/202602/dvc_horario__202602.csv
reports/dvc/202602/dvc_resumen__202602.json
reports/dvc/202602/DVC_Licitacion2025_02__202602__manifest.json
```

---

## 11. Semántica de `dvc_horario`

El archivo:

```text
reports/dvc/YYYYMM/dvc_horario__YYYYMM.csv
```

no representa un cálculo horario directo bajo `v0.2.0`.

Representa:

```text
DVC_h = suma(DVC_15min dentro de la hora)
```

Y el MA horario equivalente se calcula como:

```text
si energia_eq_h != 0:
    MAeq_h = DVC_h / energia_eq_h
si energia_eq_h == 0:
    MAeq_h = vacío
```

---

## 12. Comparación metodológica

La comparación formal se ejecuta con:

```bat
python src\licitacion_2025_02\validation\comparar_metodologias_ma_dvc.py --periodo 2026-02 --baseline _comparaciones\baseline_v0.1.0 --actual .
```

Salidas:

```text
reports/validation/202602/comparacion_metodologias__202602.xlsx
reports/validation/202602/comparacion_metodologias__202602.csv
reports/validation/202602/comparacion_metodologias__202602__resumen.json
reports/validation/202602/diagnostico_bandas_intrahora__202602.csv
```

La comparación permite revisar:

- DVC legacy total;
- DVC nuevo total;
- diferencia absoluta;
- diferencia porcentual;
- diferencia por zona;
- diferencia por día;
- diferencia por hora;
- cambios de banda intrahora;
- horas con energía equivalente cero.

---

## 13. Scripts

### 13.1 Pipeline

| Script | Estado | Función |
| --- | --- | --- |
| `src/licitacion_2025_02/pipelines/procesar_cmg_pipeline.py` | Productivo | Ejecuta el flujo MA quinceminutal. |

### 13.2 Steps MA

| Script | Estado | Función |
| --- | --- | --- |
| `extraer_cmg_barras.py` | Productivo | Extrae CMg 15min para barras de oferta. |
| `calcular_mai_15min.py` | Productivo | Calcula MAi quinceminutal. |
| `generar_reporte_ma_excel.py` | Productivo | Genera reporte MA y salidas técnicas. |
| `agregar_cmg_a_horario.py` | Legacy | Agrega CMg a hora. Solo comparación. |

### 13.3 Steps DVC

| Script | Estado | Función |
| --- | --- | --- |
| `extraer_retiros_licitacion_15min.py` | Productivo | Extrae retiros regulados 15min. |
| `calcular_factores_asignacion_dx.py` | Productivo | Calcula factores mensuales de asignación. |
| `construir_retiros_asignados_15min.py` | Productivo | Aplica factores DX manteniendo 15min. |
| `normalizar_tablas_fr_semestrales.py` | Productivo | Normaliza FR semestrales. |
| `extraer_factor_perdidas_mensual.py` | Productivo | Extrae pérdidas mensuales por sistema. |
| `construir_energia_punto_compra_15min.py` | Productivo | Construye energía punto compra 15min. |
| `generar_reporte_dvc_excel.py` | Productivo | Valoriza DVC 15min y consolida a hora. |
| `construir_retiros_asignados_1h.py` | Legacy | Retiros asignados horarios. Solo comparación. |
| `construir_energia_punto_compra_1h.py` | Legacy | Energía punto compra horaria. Solo comparación. |

### 13.4 Validación

| Script | Estado | Función |
| --- | --- | --- |
| `src/licitacion_2025_02/validation/comparar_metodologias_ma_dvc.py` | Productivo | Compara metodología legacy versus quinceminutal. |

---

## 14. Convención de signo

La energía se mantiene en kWh con el signo del balance.

La valorización DVC usa:

```text
energia_eq_mwh = energia_pto_compra_kwh * (fm_k / fm_po_zona) / -1000
DVC_15min = energia_eq_mwh * MAi_15min
```

Esta convención debe quedar explícita en el manifest del DVC.

---

## 15. Trazabilidad

Cada etapa debe generar archivos de control, principalmente:

```text
*_resumen.json
*_manifest.json
```

Los manifests deben permitir reconstruir:

- fecha de ejecución;
- metodología;
- granularidad;
- entradas;
- salidas;
- esquema;
- métricas;
- incidencias;
- validaciones.

---

## 16. Archivos que se versionan

Se versionan:

```text
src/
config/
docs/
templates/
inputs/master/
inputs/annual/
inputs/semester/
README.md
requirements.txt
pyproject.toml
.gitignore
.gitattributes
```

---

## 17. Archivos que no se versionan

No se versionan:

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

## 18. Flujo Git recomendado

Crear rama desde `dev`:

```bat
git checkout dev
git pull origin dev
git checkout -b feat/granularidad-15min-ma-dvc
```

Agregar cambios específicos:

```bat
git status
git add README.md docs
git add config
git add src
```

Evitar agregar carpetas de datos:

```text
data/
reports/
inputs/monthly/
_comparaciones/
.venv/
```

Commit documental del paso 15:

```bat
git add README.md docs
git commit -m "docs: actualiza operación mensual para cálculo quinceminutal"
git push
```

---

## 19. Validación rápida de documentación

Los archivos Markdown principales son:

```text
README.md
docs/ARQUITECTURA.md
docs/OPERACION_MENSUAL.md
docs/POLITICA_DATOS.md
docs/NOTA_METODOLOGICA_GRANULARIDAD_15MIN.md
docs/COMPARACION_METODOLOGIAS.md
```

Revisar que no queden documentos vacíos:

```bat
dir docs
```

---

## 20. Estado metodológico

- `v0.1.0`: línea base horaria legacy.
- `v0.2.0`: metodología quinceminutal productiva.

Los scripts legacy se conservan para trazabilidad, comparación y auditoría. No deben alimentar el cálculo productivo mensual.