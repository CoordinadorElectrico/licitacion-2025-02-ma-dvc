# Licitación 2025/02 — MA y DVC

Automatización técnica para el procesamiento mensual del Mecanismo Especial de Ajuste de Precios, MA, y de la Diferencia de Valorización del Contrato, DVC, asociados a la Licitación 2025/02.

El repositorio implementa un flujo auditable para procesar costos marginales, retiros regulados, asignación DX, factores de referenciación, pérdidas zonales, modulación por punto de compra, valorización DVC, reportes Excel, salidas técnicas CSV, manifests JSON y comparación metodológica.

> Repositorio privado de uso interno del Coordinador Eléctrico Nacional.

---

## 1. Propósito

Este proyecto permite ejecutar, revisar y auditar mensualmente el cálculo MA/DVC de la Licitación 2025/02 bajo una metodología reproducible, trazable y separada por etapas.

El sistema está diseñado para:

- procesar CMg quinceminutales;
- calcular MAi por zona a granularidad 15 minutos;
- preservar calendario operacional, incluyendo meses con cambio de hora;
- construir retiros asignados y energía equivalente contractual;
- valorizar DVC a granularidad quinceminutal;
- consolidar DVC horario y mensual;
- generar reportes Excel y CSV técnicos;
- generar manifests y resúmenes JSON;
- validar artefactos mediante schemas canónicos versionados;
- exportar layouts históricos únicamente cuando un consumidor lo requiera.

---

## 2. Estado metodológico

La versión estable de referencia es `v0.3.1`. La versión en desarrollo es:

```text
v0.4.0-dev — motor contractual Python, configuración tipada y schemas canónicos v2
```

Históricamente:

```text
v0.1.0: metodología horaria legacy.
v0.2.0: valorización 15min y consolidación posterior.
v0.3.0: valorización 15min con clave operacional explícita y soporte de cambio de hora.
```

La metodología productiva actual conserva la regla económica central:

```text
valorizar primero a 15 minutos y agregar después
```

y agrega una regla operacional obligatoria:

```text
usar intervalo_operacional como clave primaria de cruce, no timestamp_intervalo
```

---

## 3. Decisión metodológica principal

La línea base `v0.1.0` usaba una aproximación horaria:

```text
CMg 15min
→ CMg horario promedio
→ MA horario
→ DVC horario
→ DVC mensual
```

La metodología productiva actual es:

```text
CMg 15min
→ MAi 15min
→ Retiros asignados 15min
→ Energía punto compra 15min
→ Energía equivalente 15min
→ DVC 15min
→ DVC horario operacional consolidado
→ DVC mensual
```

La diferencia es importante porque el MA no es una función lineal del CMg. Por lo tanto:

```text
MA(promedio(CMg_15min)) ≠ promedio(MA(CMg_15min))
```

La salida `dvc_horario__YYYYMM.csv` se conserva por continuidad operativa, pero representa una consolidación posterior de valorizaciones quinceminutales, no un cálculo horario directo.

---

## 4. Calendario operacional

Desde `v0.3.0`, el cálculo usa calendario operacional. Desde la Fase 5 de `v0.4.0`, el precio indexado, PCi y MAi se calculan en Python puro.

La clave primaria de intervalo es:

```text
intervalo_operacional = {yyyymmdd}_{hora_operacional_02d}_{cuarto_hora}
```

Ejemplo:

```text
20260404_25_1
```

Campos principales:

```text
fecha_operacional
hora_operacional
cuarto_hora
hora_mes_operacional
intervalo_operacional
timestamp_referencia
timestamp_referencia_ambigua
```

El campo `timestamp_intervalo` o cualquier timestamp calendario se trata como dato auxiliar para lectura humana. No debe usarse como clave primaria de cruce, deduplicación, consolidación o comparación.

---

## 5. Esquemas canónicos de artefactos

Las fronteras productivas utilizan cinco contratos versionados:

```text
ma_interval@2.0.0
assigned_withdrawal_interval@2.0.0
purchase_point_energy_interval@2.0.0
dvc_interval@2.0.0
dvc_hour@2.0.0
```

Reglas principales:

- encabezados `snake_case`;
- zonas `Z2` y `Z3`;
- unidades en los nombres cuantitativos;
- `intervalo_operacional` como clave temporal;
- timestamps auxiliares;
- ausencia de aliases duplicados;
- `schema_version` y `artifact_type` en cada fila;
- validación Pydantic y JSON Schema;
- escritura atómica.

Los schemas ejecutables se encuentran en:

```text
config/schemas/artifacts/
```

Su sincronización se verifica con:

```bat
python tools\schemas\generate_artifact_schemas.py --check
```

La salida productiva principal es `v2`. Para consumidores existentes se dispone de una exportación explícita de representación:

```bat
ma-dvc export 2026-06 --schema v0.3
```

Esta exportación no recalcula resultados y no constituye una metodología alternativa.

Documentación completa:

```text
docs/ESQUEMAS_ARTEFACTOS.md
```

---

## 6. Cambio de hora

El sistema soporta meses con cantidad variable de horas operacionales.

Para 2026:

```text
Abril 2026:      721 horas operacionales, 2884 intervalos 15min por zona.
Septiembre 2026: 719 horas operacionales, 2876 intervalos 15min por zona.
```

En abril existe un día operacional de 25 horas:

```text
2026-04-04, hora_operacional = 25
```

Esta hora no debe colapsarse contra la hora 1 del día siguiente.

En septiembre existe un día operacional de 23 horas:

```text
2026-09-06, sin hora_operacional = 1
```

No debe crearse una hora sintética para completar 24 horas.

La cantidad de filas de `dvc_horario__YYYYMM.csv` es variable:

```text
Enero 2026:      744 filas
Febrero 2026:    672 filas
Marzo 2026:      744 filas
Abril 2026:      721 filas
Septiembre 2026: 719 filas
```

---

## 7. Documentación principal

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
5. `docs/COMPARACION_METODOLOGIAS.md` para la comparación legacy versus metodología productiva.

---

## 8. Estructura del repositorio

```text
.
├── config
│   ├── calculation_methodology.json
│   ├── calendario_operacional.json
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
│       ├── utils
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

## 9. Requisitos técnicos

* Python 3.12 o superior.
* Git.
* Microsoft Excel es opcional y se utiliza únicamente para el control independiente `ma-dvc validate excel-ma`.
* Acceso al repositorio privado.
* Dependencias Python instaladas desde `requirements.txt`.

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

## 10. Configuración

Los scripts leen configuración desde:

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

Validación de JSON:

```bat
python -m json.tool config\calculation_methodology.json > nul
python -m json.tool config\calendario_operacional.json > nul
python -m json.tool config\cmg_extract.json > nul
python -m json.tool config\dvc_extract_retiros.json > nul
python -m json.tool config\dvc_transform_retiros.json > nul
python -m json.tool config\dvc_pto_compra.json > nul
python -m json.tool config\dvc_report_excel.json > nul
```

---

## 11. Insumos

### 10.1 Insumos master

```text
inputs/master/dvc/propietarios_objetivo_licitacion_2025_02.csv
```

Define propietarios, zonas contractuales y métodos de asignación.

### 10.2 Insumos anuales

```text
inputs/annual/YYYY/dvc/perdidas_zonales/
inputs/annual/YYYY/dvc/restricciones_cge/
```

Ejemplo:

```text
inputs/annual/2026/dvc/perdidas_zonales/2026-ART-Perdidas Zonales.xlsx
inputs/annual/2026/dvc/restricciones_cge/restricciones_puntos_compra_cge__2026.csv
```

### 10.3 Insumos semestrales

```text
inputs/semester/YYYYS#/dvc/
```

Ejemplo:

```text
inputs/semester/2026S1/dvc/factores_referenciacion/
inputs/semester/2026S1/dvc/diccionario_barras_retiro/
inputs/semester/2026S1/dvc/puntos_compra/
```

### 10.4 Insumos mensuales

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

### 10.5 Archivos fuente mensuales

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

## 12. Flujo mensual productivo

El flujo productivo de `v0.4.0` en desarrollo es:

```text
1. Verificar insumos CMg 15min.
2. Verificar plantilla MA e índices.
3. Ejecutar MA quinceminutal.
4. Verificar MAi 15min y calendario operacional.
5. Verificar balances valorizados.
6. Ejecutar extracción de retiros 15min.
7. Calcular asignación DX.
8. Construir retiros asignados 15min.
9. Normalizar FR.
10. Extraer pérdidas mensuales.
11. Construir energía punto compra 15min.
12. Generar DVC 15min y DVC horario operacional consolidado.
13. Ejecutar comparación metodológica, si existe baseline.
14. Revisar manifests.
15. Aprobar reporte.
```

---

## 13. Ejecución MA

Ejecutar:

```bat
python src\licitacion_2025_02\pipelines\procesar_cmg_pipeline.py --periodo 2026-02
```

El cálculo productivo no requiere Microsoft Excel. Como control opcional en Windows:

```bat
ma-dvc validate excel-ma 2026-02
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

Cada salida MAi debe incluir:

```text
fecha_operacional
hora_operacional
hora_mes_operacional
cuarto_hora
intervalo_operacional
timestamp_referencia
timestamp_referencia_ambigua
```

---

## 14. Ejecución DVC

### 13.1 Extraer retiros 15min

```bat
python src\licitacion_2025_02\steps\extraer_retiros_licitacion_15min.py --periodo 2026-02
```

### 13.2 Calcular factores de asignación DX

```bat
python src\licitacion_2025_02\steps\calcular_factores_asignacion_dx.py --periodo 2026-02
```

### 13.3 Construir retiros asignados 15min

```bat
python src\licitacion_2025_02\steps\construir_retiros_asignados_15min.py --periodo 2026-02
```

### 13.4 Normalizar FR semestrales

```bat
python src\licitacion_2025_02\steps\normalizar_tablas_fr_semestrales.py --periodo 2026-02
```

### 13.5 Extraer pérdidas mensuales

```bat
python src\licitacion_2025_02\steps\extraer_factor_perdidas_mensual.py --periodo 2026-02
```

### 13.6 Construir energía en punto de compra 15min

```bat
python src\licitacion_2025_02\steps\construir_energia_punto_compra_15min.py --periodo 2026-02
```

### 13.7 Generar reporte DVC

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

## 15. Semántica de `dvc_horario`

El archivo:

```text
reports/dvc/YYYYMM/dvc_horario__YYYYMM.csv
```

no representa un cálculo horario directo bajo `v0.3.0`.

Representa:

```text
DVC_h_operacional = suma(DVC_15min dentro de fecha_operacional + hora_operacional)
```

El MA horario equivalente se calcula como:

```text
si energia_eq_h != 0:
    MAeq_h = DVC_h / energia_eq_h

si energia_eq_h == 0:
    MAeq_h = vacío
```

La cantidad de filas depende del calendario operacional observado del mes:

```text
31 días normales: 744 filas
30 días normales: 720 filas
Febrero 2026: 672 filas
Abril 2026: 721 filas
Septiembre 2026: 719 filas
```

---

## 16. Validaciones especiales de cambio de hora

Para abril 2026:

```text
MAi Z2: 2884 intervalos.
MAi Z3: 2884 intervalos.
DVC horario: 721 filas.
Distribución de días: 29 días de 24 horas y 1 día de 25 horas.
Debe existir 2026-04-04 hora_operacional 25.
```

Para septiembre 2026:

```text
MAi Z2: 2876 intervalos.
MAi Z3: 2876 intervalos.
DVC horario: 719 filas.
Distribución de días: 29 días de 24 horas y 1 día de 23 horas.
No debe generarse hora sintética faltante.
```

---

## 17. Comparación metodológica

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
reports/validation/202602/diagnostico_calendario_operacional__202602.csv
```

La comparación alinea por:

```text
fecha_operacional + hora_operacional
```

No debe asumir 24 horas por día ni 720 horas por mes.

---

## 18. Scripts

### 17.1 Pipeline

| Script                                                      | Estado     | Función                            |
| ----------------------------------------------------------- | ---------- | ---------------------------------- |
| `src/licitacion_2025_02/pipelines/procesar_cmg_pipeline.py` | Productivo | Ejecuta el flujo MA quinceminutal. |

### 17.2 Steps MA

| Script                        | Estado     | Función                                  |
| ----------------------------- | ---------- | ---------------------------------------- |
| `extraer_cmg_barras.py`       | Productivo | Extrae CMg 15min para barras de oferta.  |
| `calcular_mai_15min.py`       | Productivo | Calcula PrecioEnergía, PCi y MAi 15min mediante el motor Python decimal. |
| `generar_reporte_ma_excel.py` | Productivo | Genera reporte MA y salidas técnicas.    |
| `agregar_cmg_a_horario.py`    | Legacy     | Agrega CMg a hora. Solo comparación.     |

### 17.3 Steps DVC

| Script                                    | Estado     | Función                                                         |
| ----------------------------------------- | ---------- | --------------------------------------------------------------- |
| `extraer_retiros_licitacion_15min.py`     | Productivo | Extrae retiros regulados 15min.                                 |
| `calcular_factores_asignacion_dx.py`      | Productivo | Calcula factores mensuales de asignación.                       |
| `construir_retiros_asignados_15min.py`    | Productivo | Aplica factores DX y explicita calendario operacional.          |
| `normalizar_tablas_fr_semestrales.py`     | Productivo | Normaliza FR semestrales.                                       |
| `extraer_factor_perdidas_mensual.py`      | Productivo | Extrae pérdidas mensuales por sistema.                          |
| `construir_energia_punto_compra_15min.py` | Productivo | Construye energía punto compra 15min por intervalo operacional. |
| `generar_reporte_dvc_excel.py`            | Productivo | Valoriza DVC 15min y consolida a hora operacional.              |
| `construir_retiros_asignados_1h.py`       | Legacy     | Retiros asignados horarios. Solo comparación.                   |
| `construir_energia_punto_compra_1h.py`    | Legacy     | Energía punto compra horaria. Solo comparación.                 |

### 17.4 Validación

| Script                                                              | Estado     | Función                                                            |
| ------------------------------------------------------------------- | ---------- | ------------------------------------------------------------------ |
| `src/licitacion_2025_02/validation/comparar_metodologias_ma_dvc.py` | Productivo | Compara metodología legacy versus metodología productiva `v0.3.0`. |

---

## 19. Convención de signo

La energía se mantiene en kWh con el signo del balance.

La valorización DVC usa:

```text
energia_eq_mwh = energia_pto_compra_kwh * (fm_k / fm_po_zona) / -1000
DVC_15min = energia_eq_mwh * MAi_15min
```

Esta convención debe quedar explícita en el manifest del DVC.

---

## 20. Trazabilidad

Cada etapa debe generar archivos de control, principalmente:

```text
*_resumen.json
*_manifest.json
```

Los manifests deben permitir reconstruir:

* fecha de ejecución;
* metodología;
* granularidad;
* calendario operacional;
* entradas;
* salidas;
* esquema;
* métricas;
* incidencias;
* validaciones.

---

## 21. Archivos que se versionan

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

## 22. Archivos que no se versionan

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

## 23. Flujo Git recomendado

Agregar cambios específicos:

```bat
git status
git add README.md
git add docs\ARQUITECTURA.md
git add docs\OPERACION_MENSUAL.md
git add docs\POLITICA_DATOS.md
git add docs\NOTA_METODOLOGICA_GRANULARIDAD_15MIN.md
git add docs\COMPARACION_METODOLOGIAS.md
git commit -m "docs: documenta calendario operacional y cambio de hora"
git push
```

No agregar:

```text
data/
reports/
inputs/monthly/
_comparaciones/
.venv/
_runs/
```

---

## 24. Estado metodológico final

```text
v0.1.0: línea base horaria legacy.
v0.2.0: metodología quinceminutal.
v0.3.0: metodología quinceminutal con calendario operacional.
```

Los scripts legacy se conservan para trazabilidad, comparación y auditoría. No deben alimentar el cálculo productivo mensual.
