# Licitación 2025/02 — MA y DVC

Automatización técnica para el procesamiento mensual del **Mecanismo Especial de Ajuste de Precios (MA)** y la **Diferencia de Valorización del Contrato (DVC)** asociados a la Licitación 2025/02.

El proyecto permite procesar costos marginales, retiros regulados, asignación DX, factores de referenciación, pérdidas zonales, factores de modulación y reportes finales, manteniendo trazabilidad mediante archivos intermedios, salidas técnicas, resúmenes JSON y manifests de ejecución.

> Repositorio privado de uso interno del Coordinador Eléctrico Nacional.

---

## 1. Resumen ejecutivo

Este repositorio contiene el código, configuración, plantillas, documentación e insumos estructurales necesarios para ejecutar y auditar mensualmente el cálculo del MA y del DVC de la Licitación 2025/02.

El sistema fue diseñado con los siguientes criterios:

* reproducibilidad mensual;
* separación estricta entre código, insumos, resultados y reportes;
* trazabilidad por etapa de cálculo;
* validación mediante archivos intermedios;
* generación de reportes Excel;
* respaldo técnico mediante CSV, JSON y manifests;
* operación desde consola;
* versionamiento controlado en GitHub;
* conservación de una línea base metodológica para comparación.

El proceso se divide en dos bloques principales:

1. **MA**: cálculo del ajuste asociado al costo marginal y al precio contractual.
2. **DVC**: valorización de la energía contractual equivalente con el ajuste correspondiente.

La evolución metodológica definida para la versión `v0.2.0` establece que la granularidad fuente del cálculo debe ser **quinceminutal**. La salida horaria debe entenderse como una **consolidación posterior**, no como la granularidad base de valorización.

---

## 2. Decisión metodológica principal

La línea base inicial del proyecto utilizaba una metodología horaria construida a partir del promedio de cuatro costos marginales quinceminutales. Esa aproximación permitió estructurar rápidamente el proceso, pero presenta una brecha metodológica: el MA no es una función lineal del CMg.

La metodología objetivo del proyecto es:

```text
CMg 15min
→ MA 15min
→ Energía equivalente 15min
→ DVC 15min
→ DVC horario consolidado
→ DVC mensual
```

La agregación a hora debe realizarse **después** de la valorización económica, no antes.

La documentación técnica de esta decisión se encuentra en:

```text
docs/NOTA_METODOLOGICA_GRANULARIDAD_15MIN.md
```

La comparación entre la metodología horaria legacy y la metodología quinceminutal objetivo se documenta en:

```text
docs/COMPARACION_METODOLOGIAS.md
```

---

## 3. Alcance funcional

### 3.1 Bloque MA

El bloque MA considera:

* lectura del archivo mensual de CMg en resolución 15 minutos;
* extracción de barras de oferta asociadas a la licitación;
* cálculo del MA por zona;
* generación de reporte Excel;
* generación de salidas técnicas para alimentar el DVC;
* conservación de salidas legacy para comparación metodológica.

Barras de oferta consideradas:

```text
A.JAHUEL 220
CHARRUA 220
```

En la metodología objetivo, el MA debe calcularse a nivel quinceminutal. La vista horaria, cuando exista, debe ser una consolidación o variable equivalente derivada, no el insumo económico principal del DVC.

### 3.2 Bloque DVC

El bloque DVC considera:

* extracción de retiros regulados desde balances valorizados Norte y Sur;
* filtrado por propietarios asociados a la Licitación 2025/02;
* cálculo de factores de asignación DX;
* construcción de retiros asignados por zona;
* normalización de factores de referenciación semestrales;
* extracción mensual de factores de pérdidas;
* construcción de energía equivalente en punto de compra;
* aplicación de restricciones CGE;
* aplicación de factores de modulación;
* cálculo de DVC;
* consolidación horaria y mensual;
* generación de reporte Excel;
* generación de salidas técnicas y manifests.

En la metodología objetivo, la energía equivalente debe construirse a nivel quinceminutal y valorizarse contra el MA quinceminutal correspondiente.

---

## 4. Principio de diseño

El cálculo se separa en capas para evitar mezclar lógica contractual, transformación eléctrica, referenciación, pérdidas, modulación y valorización económica.

```text
1. Lectura y extracción de datos fuente
2. Asignación contractual
3. Referenciación a punto de compra
4. Aplicación de pérdidas
5. Aplicación de modulación
6. Cálculo MA
7. Valorización DVC
8. Consolidación horaria y mensual
9. Reporte y auditoría
10. Comparación metodológica
```

Esta separación permite revisar cada etapa en forma independiente antes de consolidar el resultado final.

---

## 5. Estructura del repositorio

```text
.
├── config
│   ├── cmg_extract.json
│   ├── dvc_extract_retiros.json
│   ├── dvc_pto_compra.json
│   ├── dvc_report_excel.json
│   └── dvc_transform_retiros.json
│
├── data
│   ├── raw
│   ├── staging
│   └── processed
│
├── docs
│   ├── NOTA_METODOLOGICA_GRANULARIDAD_15MIN.md
│   └── COMPARACION_METODOLOGIAS.md
│
├── inputs
│   ├── master
│   ├── annual
│   ├── semester
│   └── monthly
│
├── logs
├── reports
│   ├── ma
│   └── dvc
│
├── src
│   └── licitacion_2025_02
│       ├── pipelines
│       └── steps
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

## 6. Política de versionamiento

Este repositorio debe versionar el **sistema de cálculo**, no las corridas mensuales completas.

### 6.1 Se versiona

* código fuente;
* archivos de configuración;
* plantillas Excel;
* maestros estructurales;
* insumos anuales y semestrales controlados, cuando corresponda;
* documentación técnica;
* archivos base de estructura, como `.gitkeep`.

### 6.2 No se versiona

* archivos fuente mensuales pesados;
* balances mensuales;
* archivos procesados;
* archivos staging;
* reportes mensuales generados;
* insumos mensuales operativos;
* ambientes virtuales;
* cachés de Python;
* archivos temporales de Excel;
* carpetas locales de comparación.

Deben quedar fuera de Git:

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

## 7. Requisitos técnicos

### 7.1 Software requerido

* Python 3.12 o superior.
* Git.
* Microsoft Excel para revisión de reportes generados.
* Acceso al repositorio privado en GitHub.

### 7.2 Dependencias Python

El proyecto utiliza principalmente biblioteca estándar de Python y `openpyxl` para manipulación de archivos Excel.

Instalación recomendada desde la raíz del proyecto:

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

## 8. Insumos del proceso

Los insumos se organizan según su estabilidad temporal.

### 8.1 Insumos estructurales

Ubicación:

```text
inputs/master/dvc/
```

Archivo principal:

```text
propietarios_objetivo_licitacion_2025_02.csv
```

Este archivo define el universo de propietarios o grupos balance asociados a la licitación, su zona contractual y el método de asignación aplicable.

### 8.2 Insumos anuales

Ubicación:

```text
inputs/annual/YYYY/dvc/
```

Archivos utilizados:

```text
perdidas_zonales/2026-ART-Perdidas Zonales.xlsx
restricciones_cge/restricciones_puntos_compra_cge__2026.csv
```

Uso:

* `2026-ART-Perdidas Zonales.xlsx`: contiene los factores de pérdidas por mes y sistema.
* `restricciones_puntos_compra_cge__2026.csv`: define restricciones aplicables a barras de punto de compra CGE por zona.

Antes de ejecutar el DVC de un mes, se debe verificar que el archivo de pérdidas contenga la información del mes a procesar.

### 8.3 Insumos semestrales

Ubicación:

```text
inputs/semester/YYYYS#/dvc/
```

Para el primer semestre de 2026:

```text
inputs/semester/2026S1/dvc/
```

Archivos utilizados:

```text
factores_referenciacion/FR_Tablas_1erSem2026.xlsx
diccionario_barras_retiro/diccionario_barras_retiro_fr__2026S1.csv
puntos_compra/puntos_compra_licitacion_2025_02__2026S1.csv
```

Uso:

* `FR_Tablas_1erSem2026.xlsx`: tablas de factores de referenciación.
* `diccionario_barras_retiro_fr__2026S1.csv`: homologación entre barras del balance y barras de las tablas FR.
* `puntos_compra_licitacion_2025_02__2026S1.csv`: universo de barras de punto de compra consideradas.

### 8.4 Insumos mensuales

Ubicación:

```text
inputs/monthly/YYYYMM/dvc/
```

Ejemplo febrero 2026:

```text
inputs/monthly/202602/dvc/
```

Archivos requeridos:

```text
asignacion_dx/Asignacion DX 2602Def.csv
modulacion/modulacion_puntos_compra__202602.csv
```

Uso:

* `Asignacion DX YYMMDef.csv`: permite calcular el porcentaje de asignación contractual aplicable a la Licitación 2025/02 para propietarios no-CGE.
* `modulacion_puntos_compra__YYYYMM.csv`: contiene factores de modulación `fm` por barra de punto de compra, conforme al decreto vigente para el período de facturación.

Los insumos mensuales no se versionan en Git.

---

## 9. Archivos fuente mensuales

Los archivos fuente del mes se almacenan en:

```text
data/raw/YYYYMM/
```

Ejemplo febrero 2026:

```text
data/raw/202602/
```

### 9.1 CMg mensual

```text
data/raw/202602/cmg/cmg2602_15min_formateado.csv
```

### 9.2 Balances valorizados

```text
data/raw/202602/balance/Medidas_Valorizadas_15min_Norte Distribución.csv
data/raw/202602/balance/Medidas_Valorizadas_15min_Sur Distribución.csv
```

Estos archivos no deben versionarse en Git.

---

## 10. Flujo mensual objetivo

El flujo mensual objetivo para la metodología quinceminutal es:

```text
1. Verificar insumos CMg 15min.
2. Verificar plantilla MA e índices CNE.
3. Extraer CMg 15min de barras de oferta.
4. Calcular MAi 15min por zona.
5. Generar reporte MA y salidas técnicas.
6. Verificar balances valorizados del mes.
7. Extraer retiros de la licitación en 15min.
8. Calcular factores de asignación DX.
9. Construir retiros asignados 15min.
10. Normalizar FR semestrales.
11. Extraer factores de pérdidas mensuales.
12. Construir energía equivalente en punto de compra 15min.
13. Calcular DVC 15min.
14. Consolidar DVC horario y mensual.
15. Generar reporte DVC.
16. Ejecutar comparación metodológica contra baseline, cuando corresponda.
17. Revisar manifests, resúmenes y archivos de auditoría.
```

Mientras la refactorización esté en desarrollo, los scripts con sufijo `1h` deben entenderse como línea base legacy o soporte de comparación, no como la metodología objetivo definitiva.

---

## 11. Ejecución del MA

### 11.1 Revisión previa obligatoria

Antes de ejecutar el MA, revisar la plantilla:

```text
templates/ma/MA_Licitacion2025_02_template.xlsx
```

Validar especialmente:

* hoja `Indices_CNE`;
* existencia del índice `Index_2_CPI` aplicable;
* hoja `Precio`;
* fórmulas de precio indexado;
* parámetros del mecanismo;
* consistencia de las hojas base usadas por el reporte.

Si el índice no está actualizado, el precio contractual indexado puede quedar incorrecto y afectar el cálculo del `MAi`.

### 11.2 Pipeline MA legacy

La línea base inicial ejecuta:

```bat
python src\licitacion_2025_02\pipelines\procesar_cmg_pipeline.py --periodo 2026-02
```

Flujo legacy:

```text
1. extraer_cmg_barras.py
2. agregar_cmg_a_horario.py
3. generar_reporte_ma_excel.py
```

Este flujo se conserva como referencia de comparación contra `v0.1.0`.

### 11.3 Pipeline MA objetivo

La metodología objetivo debe evolucionar hacia:

```text
1. extraer_cmg_barras.py
2. calcular_mai_15min.py
3. generar_reporte_ma_excel.py
```

Salidas objetivo esperadas:

```text
data/processed/YYYYMM/ma/15min/
data/processed/YYYYMM/ma/mai_15min/
reports/ma/YYYYMM/
```

---

## 12. Ejecución del DVC

El DVC se ejecuta por etapas independientes para permitir revisión y control entre pasos.

### 12.1 Paso 1 — Extraer retiros de la licitación

```bat
python src\licitacion_2025_02\steps\extraer_retiros_licitacion_15min.py --periodo 2026-02
```

Salida principal:

```text
data/processed/202602/dvc/retiros/retiros_licitacion_15min__202602.csv
```

### 12.2 Paso 2 — Calcular factores de asignación DX

```bat
python src\licitacion_2025_02\steps\calcular_factores_asignacion_dx.py --periodo 2026-02
```

Salida principal:

```text
data/processed/202602/dvc/asignacion/factores_asignacion_dx__202602.csv
```

### 12.3 Paso 3 legacy — Construir retiros asignados horarios

```bat
python src\licitacion_2025_02\steps\construir_retiros_asignados_1h.py --periodo 2026-02
```

Salida legacy:

```text
data/processed/202602/dvc/retiros_asignados_1h/
```

### 12.4 Paso 3 objetivo — Construir retiros asignados quinceminutales

Salida objetivo esperada:

```text
data/processed/YYYYMM/dvc/retiros_asignados_15min/
```

### 12.5 Paso 4 — Normalizar tablas FR semestrales

```bat
python src\licitacion_2025_02\steps\normalizar_tablas_fr_semestrales.py --periodo 2026-02
```

Salida principal:

```text
data/staging/202602/dvc/reference/fr_normalizados__2026S1.csv
```

### 12.6 Paso 5 — Extraer factores de pérdidas mensuales

Antes de ejecutar este paso, verificar que el archivo anual de pérdidas tenga cargado el mes correspondiente.

```bat
python src\licitacion_2025_02\steps\extraer_factor_perdidas_mensual.py --periodo 2026-02
```

Salida principal:

```text
data/staging/202602/dvc/reference/factores_perdidas__202602.csv
```

### 12.7 Paso 6 legacy — Construir energía en punto de compra horario

```bat
python src\licitacion_2025_02\steps\construir_energia_punto_compra_1h.py --periodo 2026-02
```

Salida legacy:

```text
data/processed/202602/dvc/pto_compra_1h/
```

### 12.8 Paso 6 objetivo — Construir energía en punto de compra quinceminutal

Salida objetivo esperada:

```text
data/processed/YYYYMM/dvc/pto_compra_15min/
```

### 12.9 Paso 7 — Generar reporte final DVC

```bat
python src\licitacion_2025_02\steps\generar_reporte_dvc_excel.py --periodo 2026-02
```

Salidas finales esperadas:

```text
reports/dvc/YYYYMM/DVC_Licitacion2025_02__YYYYMM.xlsx
reports/dvc/YYYYMM/dvc_15min__YYYYMM.csv
reports/dvc/YYYYMM/dvc_horario__YYYYMM.csv
reports/dvc/YYYYMM/dvc_resumen__YYYYMM.json
reports/dvc/YYYYMM/DVC_Licitacion2025_02__YYYYMM__manifest.json
```

En la metodología objetivo, `dvc_horario__YYYYMM.csv` debe representar la consolidación de cuatro intervalos quinceminutales valorizados previamente.

---

## 13. Reportes finales

### 13.1 Reporte MA

```text
reports/ma/YYYYMM/MA_Licitacion2025_02__YYMM.xlsx
```

Ejemplo:

```text
reports/ma/202602/MA_Licitacion2025_02__2602.xlsx
```

### 13.2 Reporte DVC

```text
reports/dvc/YYYYMM/DVC_Licitacion2025_02__YYYYMM.xlsx
```

Ejemplo:

```text
reports/dvc/202602/DVC_Licitacion2025_02__202602.xlsx
```

### 13.3 Reportes de validación metodológica

```text
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM.xlsx
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM.csv
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM__resumen.json
```

---

## 14. Archivos técnicos relevantes

### 14.1 Línea base legacy

```text
data/processed/YYYYMM/ma/mai/mai_1h__z2__YYYYMM.csv
data/processed/YYYYMM/ma/mai/mai_1h__z3__YYYYMM.csv

data/processed/YYYYMM/dvc/retiros_asignados_1h/
data/processed/YYYYMM/dvc/pto_compra_1h/
```

### 14.2 Metodología objetivo

```text
data/processed/YYYYMM/ma/mai_15min/mai_15min__z2__YYYYMM.csv
data/processed/YYYYMM/ma/mai_15min/mai_15min__z3__YYYYMM.csv

data/processed/YYYYMM/dvc/retiros_asignados_15min/
data/processed/YYYYMM/dvc/pto_compra_15min/

reports/dvc/YYYYMM/dvc_15min__YYYYMM.csv
reports/dvc/YYYYMM/dvc_horario__YYYYMM.csv
reports/dvc/YYYYMM/dvc_resumen__YYYYMM.json
```

---

## 15. Scripts del proyecto

### 15.1 Pipeline

| Script                                                      | Función                                                                                        |
| ----------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| `src/licitacion_2025_02/pipelines/procesar_cmg_pipeline.py` | Ejecuta el flujo MA. Debe evolucionar desde el flujo horario legacy hacia el cálculo MA 15min. |

### 15.2 Steps MA

| Script                        |         Estado | Función                                                              |
| ----------------------------- | -------------: | -------------------------------------------------------------------- |
| `extraer_cmg_barras.py`       |        Vigente | Extrae barras de oferta desde CMg 15 minutos.                        |
| `agregar_cmg_a_horario.py`    |         Legacy | Agrega CMg 15min a resolución horaria. Se conserva para comparación. |
| `calcular_mai_15min.py`       |       Objetivo | Calcula MAi con granularidad quinceminutal.                          |
| `generar_reporte_ma_excel.py` | A refactorizar | Genera reporte MA y salidas técnicas.                                |

### 15.3 Steps DVC

| Script                                    |         Estado | Función                                                                     |
| ----------------------------------------- | -------------: | --------------------------------------------------------------------------- |
| `extraer_retiros_licitacion_15min.py`     |        Vigente | Extrae retiros regulados 15min asociados a la licitación.                   |
| `calcular_factores_asignacion_dx.py`      |        Vigente | Calcula factores de asignación contractual.                                 |
| `construir_retiros_asignados_1h.py`       |         Legacy | Construye retiros asignados horarios. Se conserva para comparación.         |
| `construir_retiros_asignados_15min.py`    |       Objetivo | Construye retiros asignados quinceminutales.                                |
| `normalizar_tablas_fr_semestrales.py`     |        Vigente | Normaliza factores de referenciación semestrales.                           |
| `extraer_factor_perdidas_mensual.py`      |        Vigente | Extrae factores de pérdidas del mes.                                        |
| `construir_energia_punto_compra_1h.py`    |         Legacy | Construye energía horaria en punto de compra. Se conserva para comparación. |
| `construir_energia_punto_compra_15min.py` |       Objetivo | Construye energía quinceminutal en punto de compra.                         |
| `generar_reporte_dvc_excel.py`            | A refactorizar | Genera reporte final DVC, CSV técnico, resumen y manifest.                  |

### 15.4 Validación

| Script                                                              |   Estado | Función                                                              |
| ------------------------------------------------------------------- | -------: | -------------------------------------------------------------------- |
| `src/licitacion_2025_02/validation/comparar_metodologias_ma_dvc.py` | Objetivo | Compara metodología legacy horaria contra metodología quinceminutal. |

---

## 16. Validaciones recomendadas

### 16.1 Después del MA

* Verificar existencia de salidas MA.
* Verificar cantidad esperada de intervalos.
* Revisar reporte Excel MA.
* Validar que la metodología usada esté declarada en el manifest.
* Identificar horas con cambios de banda intrahora, cuando corresponda.

### 16.2 Después de extracción de retiros

* Revisar número de claves únicas.
* Revisar resumen por propietario.
* Revisar resumen por zona.
* Validar propietarios sin registros.
* Verificar que la granularidad 15min se mantiene.

### 16.3 Después de asignación DX

* Revisar propietarios con denominador cero.
* Revisar factores iguales a cero.
* Revisar factores superiores a uno.
* Revisar que los propietarios directos tengan factor 1 cuando corresponda.

### 16.4 Después de referenciación y pérdidas

* Revisar barras de retiro sin FR.
* Revisar ajustes CGE.
* Revisar cantidad de barras de punto de compra por zona.
* Revisar energía equivalente por zona.
* Validar conservación de granularidad 15min en la metodología objetivo.

### 16.5 Después del reporte DVC

* Revisar `dvc_resumen__YYYYMM.json`.
* Revisar signo y orden de magnitud del DVC.
* Revisar Excel final.
* Revisar manifest de metodología.
* Ejecutar comparación contra baseline cuando exista.

---

## 17. Comparación metodológica

La carpeta local de comparación se usa para conservar resultados generados con la línea base `v0.1.0`:

```text
_comparaciones/baseline_v0.1.0/
```

Esta carpeta no se versiona.

La comparación debe permitir responder:

* cuánto cambia el DVC mensual;
* cuánto cambia por zona;
* qué horas concentran la diferencia;
* si las diferencias se explican por cambios de banda intrahora;
* si existen efectos relevantes por ponderación de energía;
* cuál es el MA horario equivalente resultante bajo la metodología 15min.

La metodología de comparación se documenta en:

```text
docs/COMPARACION_METODOLOGIAS.md
```

---

## 18. Comandos frecuentes

### 18.1 Activar ambiente virtual

```bat
cd /d "C:\Trabajo\licitacion-2025-02-ma-dvc"
.venv\Scripts\activate
```

### 18.2 Ejecutar MA legacy

```bat
python src\licitacion_2025_02\pipelines\procesar_cmg_pipeline.py --periodo 2026-02
```

### 18.3 Ejecutar DVC legacy por etapas

```bat
python src\licitacion_2025_02\steps\extraer_retiros_licitacion_15min.py --periodo 2026-02
python src\licitacion_2025_02\steps\calcular_factores_asignacion_dx.py --periodo 2026-02
python src\licitacion_2025_02\steps\construir_retiros_asignados_1h.py --periodo 2026-02
python src\licitacion_2025_02\steps\normalizar_tablas_fr_semestrales.py --periodo 2026-02
python src\licitacion_2025_02\steps\extraer_factor_perdidas_mensual.py --periodo 2026-02
python src\licitacion_2025_02\steps\construir_energia_punto_compra_1h.py --periodo 2026-02
python src\licitacion_2025_02\steps\generar_reporte_dvc_excel.py --periodo 2026-02
```

### 18.4 Revisar estado Git

```bat
git status
```

### 18.5 Ver archivos ignorados

```bat
git status --ignored
```

---

## 19. Convención de períodos

Los scripts aceptan períodos en formato:

```text
YYYY-MM
YYYYMM
YYMM
```

Ejemplos válidos:

```bat
--periodo 2026-02
--periodo 202602
--yymm 2602
```

La convención recomendada para operación mensual es:

```bat
--periodo YYYY-MM
```

---

## 20. Convención de salidas

Las salidas mensuales usan dos identificadores:

| Identificador |  Ejemplo | Uso                        |
| ------------- | -------: | -------------------------- |
| `YYYYMM`      | `202602` | Carpetas mensuales y DVC.  |
| `YYMM`        |   `2602` | Archivos CMg y reporte MA. |

Ejemplos:

```text
reports/ma/202602/MA_Licitacion2025_02__2602.xlsx
reports/dvc/202602/DVC_Licitacion2025_02__202602.xlsx
```

---

## 21. Trazabilidad

Cada etapa debe generar archivos de control, normalmente en formato JSON, con información de:

* fecha de creación;
* metodología de cálculo;
* granularidad fuente;
* granularidad de reporte;
* rutas de entrada;
* rutas de salida;
* cantidad de filas leídas;
* cantidad de filas generadas;
* cantidad de registros únicos;
* métricas de validación;
* incidencias detectadas.

Estos archivos permiten reconstruir y auditar la ejecución mensual sin depender exclusivamente del Excel final.

---

## 22. Flujo Git recomendado

La rama `main` representa versiones estables.

La rama `dev` se utiliza para integración.

Las mejoras se desarrollan en ramas específicas desde `dev`.

Flujo recomendado:

```bat
git checkout dev
git pull origin dev
git checkout -b feat/granularidad-15min-ma-dvc
```

Luego de modificar y probar:

```bat
git status
git add README.md docs config src
git commit -m "docs: documenta cambio metodológico a granularidad quinceminutal"
git push -u origin feat/granularidad-15min-ma-dvc
```

Posteriormente se debe abrir Pull Request hacia `dev`.

Cuando `dev` esté validada, se debe abrir Pull Request hacia `main`.

---

## 23. Buenas prácticas operativas

* Ejecutar siempre desde la raíz del proyecto.
* No modificar manualmente archivos generados en `data/processed`.
* No usar como insumo un archivo mensual de otro período.
* Validar la plantilla MA antes de ejecutar el MA.
* Validar la existencia de factores de pérdidas antes de ejecutar el paso correspondiente.
* Mantener los nombres de archivos exactamente como los espera la configuración.
* Revisar manifests ante cualquier diferencia relevante.
* No subir archivos pesados al repositorio.
* No versionar datos mensuales operativos.
* Documentar cualquier cambio metodológico en `docs/`.
* Conservar baseline antes de refactorizaciones metodológicas.
* Comparar resultados antes/después mediante herramienta reproducible, no mediante inspección manual aislada.

---

## 24. Estado del proyecto

El repositorio cuenta con una línea base inicial `v0.1.0` y una ruta de evolución metodológica hacia `v0.2.0`.

La línea base `v0.1.0` conserva la implementación horaria inicial.

La versión objetivo `v0.2.0` debe incorporar:

* cálculo MA quinceminutal;
* energía equivalente quinceminutal;
* DVC quinceminutal;
* consolidación horaria posterior;
* MA horario equivalente;
* comparación auditada contra la metodología legacy;
* documentación metodológica formal.

---

## 25. Contacto interno

Repositorio desarrollado para uso interno del Coordinador Eléctrico Nacional en el contexto del procesamiento mensual de la Licitación 2025/02.
