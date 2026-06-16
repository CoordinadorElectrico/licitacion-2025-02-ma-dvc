# Licitación 2025/02 — MA y DVC

Automatización técnica para el procesamiento mensual del **Mecanismo de Ajuste de Precios (MA)** y la **Diferencia de Valorización del Contrato (DVC)** asociados a la Licitación 2025/02.

El proyecto permite procesar costos marginales, retiros regulados, asignación DX, factores de referenciación, pérdidas zonales, factores de modulación y reportes finales, manteniendo trazabilidad completa mediante archivos intermedios, manifests y salidas auditables.

> Repositorio privado de uso interno del Coordinador Eléctrico Nacional.

---

## 1. Resumen ejecutivo

Este repositorio contiene el código, configuración, plantillas e insumos estructurales necesarios para ejecutar mensualmente el cálculo del MA y del DVC de la Licitación 2025/02.

El flujo fue diseñado bajo los siguientes criterios:

* reproducibilidad mensual;
* separación entre código, insumos y resultados;
* trazabilidad por etapa;
* validación mediante archivos intermedios;
* generación de reportes oficiales en Excel;
* respaldo técnico mediante CSV, JSON y manifests;
* operación simple desde consola;
* preparación para versionamiento en GitHub.

El proceso se divide en dos bloques principales:

1. **MA**: cálculo del vector horario `MAi` por zona.
2. **DVC**: valorización horaria y mensual de la energía contractual con el `MAi` correspondiente.

---

## 2. Alcance funcional

El proyecto implementa las siguientes capacidades:

### Bloque MA

* Lectura del archivo mensual de costos marginales cada 15 minutos.
* Extracción de las barras de oferta asociadas a la licitación:

  * `A.JAHUEL 220`
  * `CHARRUA 220`
* Agregación de CMg desde resolución 15 minutos a resolución horaria.
* Generación del reporte Excel mensual del MA.
* Exportación técnica de vectores `MAi` por zona:

  * Zona 2
  * Zona 3

### Bloque DVC

* Extracción de retiros regulados desde balances valorizados Norte y Sur.
* Filtrado por propietarios/grupos balance asociados a la Licitación 2025/02.
* Cálculo de factores mensuales de asignación DX.
* Construcción de retiros asignados horarios por zona.
* Normalización de factores de referenciación semestrales.
* Extracción mensual de factores de pérdidas por sistema.
* Transformación de energía desde punto de retiro a punto de compra.
* Aplicación de restricciones especiales CGE.
* Aplicación de factores de modulación.
* Cálculo del DVC horario por zona.
* Consolidación mensual del DVC.
* Generación de reporte final Excel y salidas técnicas.

---

## 3. Principio de diseño

El cálculo está separado en capas para evitar mezclar lógica contractual, transformación eléctrica y valorización económica.

```text
1. Extracción de datos
2. Asignación contractual
3. Referenciación y pérdidas
4. Modulación
5. Valorización económica
6. Reporte y auditoría
```

Esta separación permite revisar cada etapa en forma independiente antes de consolidar el resultado final.

---

## 4. Estructura del repositorio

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
├── inputs
│   ├── master
│   ├── annual
│   ├── semester
│   └── monthly
│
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
├── docs
├── logs
├── README.md
├── requirements.txt
├── pyproject.toml
├── .gitignore
└── .gitattributes
```

---

## 5. Política de versionamiento

Este repositorio debe versionar el **sistema de cálculo**, no las corridas mensuales completas.

### Se versiona

* Código fuente.
* Archivos de configuración.
* Plantillas Excel.
* Maestros estructurales.
* Insumos anuales y semestrales controlados, cuando corresponda.
* Documentación técnica.
* Archivos base de estructura, como `.gitkeep`.

### No se versiona

* Archivos fuente mensuales pesados.
* Balances mensuales.
* Archivos procesados.
* Archivos staging.
* Reportes mensuales generados.
* Insumos mensuales operativos.
* Ambientes virtuales.
* Cachés de Python.
* Archivos temporales de Excel.

En particular, deben quedar fuera de Git:

```text
data/raw/
data/staging/
data/processed/
reports/
inputs/monthly/
.venv/
__pycache__/
```

---

## 6. Requisitos técnicos

### Software requerido

* Python 3.12 o superior.
* Git.
* Microsoft Excel para revisión de reportes generados.
* Acceso al repositorio privado en GitHub.

### Dependencias Python

El proyecto utiliza principalmente biblioteca estándar de Python y `openpyxl` para manipulación de archivos Excel.

Instalación recomendada:

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

---

## 7. Configuración inicial del entorno

Desde la raíz del proyecto:

```bat
cd "Licitación 2025_02"
```

Crear y activar ambiente virtual:

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate
```

Instalar dependencias:

```bat
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Verificar instalación:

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

---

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
* `restricciones_puntos_compra_cge__2026.csv`: define las barras de punto de compra permitidas para CGE por zona.

Antes de ejecutar el DVC de un mes, se debe verificar que el archivo de pérdidas contenga la información del mes a procesar.

---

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

* `FR_Tablas_1erSem2026.xlsx`: tablas oficiales de factores de referenciación.
* `diccionario_barras_retiro_fr__2026S1.csv`: homologación entre barras del balance y barras de las tablas FR.
* `puntos_compra_licitacion_2025_02__2026S1.csv`: universo de barras de punto de compra consideradas en el proceso.

---

### 8.4 Insumos mensuales

Ubicación:

```text
inputs/monthly/YYYYMM/dvc/
```

Para febrero de 2026:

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
* `modulacion_puntos_compra__YYYYMM.csv`: contiene los factores de modulación `fm` por barra de punto de compra, conforme al decreto vigente para el período de facturación.

---

## 9. Archivos fuente mensuales

Los archivos fuente del mes se almacenan en:

```text
data/raw/YYYYMM/
```

Para febrero de 2026:

```text
data/raw/202602/
```

### CMg mensual

```text
data/raw/202602/cmg/cmg2602_15min_formateado.csv
```

### Balances valorizados

```text
data/raw/202602/balance/Medidas_Valorizadas_15min_Norte Distribución.csv
data/raw/202602/balance/Medidas_Valorizadas_15min_Sur Distribución.csv
```

Estos archivos no deben versionarse en Git.

---

## 10. Flujo mensual completo

El flujo mensual debe ejecutarse en este orden:

```text
1. Validar plantilla MA e índices CNE.
2. Ejecutar MA.
3. Validar salidas MAi.
4. Preparar insumos mensuales DVC.
5. Ejecutar extracción de retiros.
6. Calcular factores de asignación DX.
7. Construir retiros asignados horarios.
8. Normalizar FR semestrales.
9. Extraer pérdidas mensuales.
10. Construir energía en punto de compra.
11. Generar reporte final DVC.
12. Revisar reportes y manifests.
```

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
* hoja base `cmgYYMM_1h__BARRA`.

Si el índice no está actualizado, el precio contractual indexado puede quedar incorrecto y afectar el cálculo del `MAi`.

---

### 11.2 Ejecutar pipeline MA

Desde la raíz del proyecto:

```bat
python src\licitacion_2025_02\pipelines\procesar_cmg_pipeline.py --periodo 2026-02
```

El pipeline ejecuta:

```text
1. extraer_cmg_barras.py
2. agregar_cmg_a_horario.py
3. generar_reporte_ma_excel.py
```

---

### 11.3 Salidas MA

Para febrero 2026:

```text
data/processed/202602/ma/15min/
data/processed/202602/ma/1h/
data/processed/202602/ma/mai/
reports/ma/202602/
```

Archivos principales:

```text
data/processed/202602/ma/mai/mai_1h__z2__202602.csv
data/processed/202602/ma/mai/mai_1h__z3__202602.csv
reports/ma/202602/MA_Licitacion2025_02__2602.xlsx
```

Los archivos `mai_1h__z2__YYYYMM.csv` y `mai_1h__z3__YYYYMM.csv` son insumos técnicos del DVC.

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

Salidas de control:

```text
retiros_licitacion_15min__202602__claves.csv
retiros_licitacion_15min__202602__resumen.json
retiros_licitacion_15min__202602__resumen_por_propietario.csv
retiros_licitacion_15min__202602__resumen_por_zona.csv
retiros_licitacion_15min__202602__manifest.json
```

---

### 12.2 Paso 2 — Calcular factores de asignación DX

```bat
python src\licitacion_2025_02\steps\calcular_factores_asignacion_dx.py --periodo 2026-02
```

Salida principal:

```text
data/processed/202602/dvc/asignacion/factores_asignacion_dx__202602.csv
```

---

### 12.3 Paso 3 — Construir retiros asignados horarios

```bat
python src\licitacion_2025_02\steps\construir_retiros_asignados_1h.py --periodo 2026-02
```

Salidas principales:

```text
data/processed/202602/dvc/retiros_asignados_1h/retiros_asignados_1h__z2__202602.csv
data/processed/202602/dvc/retiros_asignados_1h/retiros_asignados_1h__z3__202602.csv
```

---

### 12.4 Paso 4 — Normalizar tablas FR semestrales

```bat
python src\licitacion_2025_02\steps\normalizar_tablas_fr_semestrales.py --periodo 2026-02
```

Salida principal:

```text
data/staging/202602/dvc/reference/fr_normalizados__2026S1.csv
```

---

### 12.5 Paso 5 — Extraer factores de pérdidas mensuales

Antes de ejecutar este paso, verificar que el archivo anual de pérdidas tenga cargado el mes correspondiente.

```bat
python src\licitacion_2025_02\steps\extraer_factor_perdidas_mensual.py --periodo 2026-02
```

Salida principal:

```text
data/staging/202602/dvc/reference/factores_perdidas__202602.csv
```

---

### 12.6 Paso 6 — Construir energía en punto de compra

```bat
python src\licitacion_2025_02\steps\construir_energia_punto_compra_1h.py --periodo 2026-02
```

Salidas principales:

```text
data/processed/202602/dvc/pto_compra_1h/energia_pto_compra_1h__z2__202602.csv
data/processed/202602/dvc/pto_compra_1h/energia_pto_compra_1h__z3__202602.csv
```

Salidas de auditoría:

```text
energia_pto_compra_1h__202602__detalle_auditoria.csv
energia_pto_compra_1h__202602__fr_ajustados_cge.csv
energia_pto_compra_1h__202602__barras_retiro_sin_fr.csv
energia_pto_compra_1h__202602__resumen.json
energia_pto_compra_1h__202602__manifest.json
```

---

### 12.7 Paso 7 — Generar reporte final DVC

```bat
python src\licitacion_2025_02\steps\generar_reporte_dvc_excel.py --periodo 2026-02
```

Salidas finales:

```text
reports/dvc/202602/DVC_Licitacion2025_02__202602.xlsx
reports/dvc/202602/dvc_horario__202602.csv
reports/dvc/202602/dvc_resumen__202602.json
reports/dvc/202602/DVC_Licitacion2025_02__202602__manifest.json
```

---

## 13. Reportes finales

### Reporte MA

```text
reports/ma/YYYYMM/MA_Licitacion2025_02__YYMM.xlsx
```

Ejemplo:

```text
reports/ma/202602/MA_Licitacion2025_02__2602.xlsx
```

### Reporte DVC

```text
reports/dvc/YYYYMM/DVC_Licitacion2025_02__YYYYMM.xlsx
```

Ejemplo:

```text
reports/dvc/202602/DVC_Licitacion2025_02__202602.xlsx
```

---

## 14. Archivos técnicos relevantes

### Vectores MAi

```text
data/processed/YYYYMM/ma/mai/mai_1h__z2__YYYYMM.csv
data/processed/YYYYMM/ma/mai/mai_1h__z3__YYYYMM.csv
```

### Energía en punto de compra

```text
data/processed/YYYYMM/dvc/pto_compra_1h/energia_pto_compra_1h__z2__YYYYMM.csv
data/processed/YYYYMM/dvc/pto_compra_1h/energia_pto_compra_1h__z3__YYYYMM.csv
```

### DVC horario consolidado

```text
reports/dvc/YYYYMM/dvc_horario__YYYYMM.csv
```

### Resumen mensual DVC

```text
reports/dvc/YYYYMM/dvc_resumen__YYYYMM.json
```

---

## 15. Scripts del proyecto

### Pipeline

| Script                                                      | Función                           |
| ----------------------------------------------------------- | --------------------------------- |
| `src/licitacion_2025_02/pipelines/procesar_cmg_pipeline.py` | Ejecuta el flujo completo del MA. |

### Steps MA

| Script                        | Función                                       |
| ----------------------------- | --------------------------------------------- |
| `extraer_cmg_barras.py`       | Extrae barras de oferta desde CMg 15 minutos. |
| `agregar_cmg_a_horario.py`    | Agrega CMg 15 minutos a resolución horaria.   |
| `generar_reporte_ma_excel.py` | Genera reporte MA y exporta vectores MAi.     |

### Steps DVC

| Script                                 | Función                                                            |
| -------------------------------------- | ------------------------------------------------------------------ |
| `extraer_retiros_licitacion_15min.py`  | Extrae retiros regulados asociados a la licitación.                |
| `calcular_factores_asignacion_dx.py`   | Calcula factores de asignación contractual mediante Asignación DX. |
| `construir_retiros_asignados_1h.py`    | Construye retiros asignados horarios por zona.                     |
| `normalizar_tablas_fr_semestrales.py`  | Normaliza factores de referenciación semestrales.                  |
| `extraer_factor_perdidas_mensual.py`   | Extrae factores de pérdidas del mes.                               |
| `construir_energia_punto_compra_1h.py` | Construye energía horaria en punto de compra.                      |
| `generar_reporte_dvc_excel.py`         | Genera reporte final DVC.                                          |

---

## 16. Validaciones recomendadas

Después del MA:

* Verificar que existan los archivos `mai_1h__z2__YYYYMM.csv` y `mai_1h__z3__YYYYMM.csv`.
* Verificar que ambos tengan la cantidad de horas esperada del mes.
* Revisar que el reporte Excel MA haya sido generado.

Después de extracción de retiros:

* Revisar número de claves únicas.
* Revisar resumen por propietario.
* Revisar resumen por zona.
* Validar propietarios sin registros.

Después de asignación DX:

* Revisar propietarios con denominador cero.
* Revisar factores iguales a cero.
* Revisar que los propietarios CGE directos tengan factor 1.

Después de referenciación:

* Revisar `barras_retiro_sin_fr`.
* Revisar `fr_ajustados_cge`.
* Revisar que no existan incidencias críticas.
* Revisar cantidad de barras de punto de compra por zona.

Después del reporte DVC:

* Revisar `dvc_resumen__YYYYMM.json`.
* Revisar signo y orden de magnitud del DVC.
* Revisar Excel final.
* Comparar con mes anterior cuando aplique.

---

## 17. Comandos frecuentes

### Activar ambiente virtual

```bat
.venv\Scripts\activate
```

### Ejecutar MA

```bat
python src\licitacion_2025_02\pipelines\procesar_cmg_pipeline.py --periodo 2026-02
```

### Ejecutar DVC completo por etapas

```bat
python src\licitacion_2025_02\steps\extraer_retiros_licitacion_15min.py --periodo 2026-02
python src\licitacion_2025_02\steps\calcular_factores_asignacion_dx.py --periodo 2026-02
python src\licitacion_2025_02\steps\construir_retiros_asignados_1h.py --periodo 2026-02
python src\licitacion_2025_02\steps\normalizar_tablas_fr_semestrales.py --periodo 2026-02
python src\licitacion_2025_02\steps\extraer_factor_perdidas_mensual.py --periodo 2026-02
python src\licitacion_2025_02\steps\construir_energia_punto_compra_1h.py --periodo 2026-02
python src\licitacion_2025_02\steps\generar_reporte_dvc_excel.py --periodo 2026-02
```

### Revisar estado Git

```bat
git status
```

### Ver archivos ignorados

```bat
git status --ignored
```

---

## 18. Convención de períodos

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

La convención principal recomendada para operación mensual es:

```bat
--periodo YYYY-MM
```

---

## 19. Convención de salidas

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

## 20. Trazabilidad

Cada etapa genera archivos de control, normalmente en formato JSON, con información de:

* fecha de creación;
* rutas de entrada;
* rutas de salida;
* cantidad de filas leídas;
* cantidad de filas generadas;
* cantidad de registros únicos;
* métricas de validación;
* incidencias detectadas.

Estos archivos permiten reconstruir y auditar la ejecución mensual sin depender exclusivamente del Excel final.

---

## 21. Flujo Git recomendado

La rama `main` debe representar versiones estables del proyecto.

La rama `dev` debe usarse para integración y mejoras.

Flujo recomendado:

```bat
git checkout dev
git pull
git checkout -b feature/nombre-corto-del-cambio
```

Luego de modificar y probar:

```bat
git status
git add src config docs templates inputs\master inputs\annual inputs\semester
git commit -m "feat: descripcion breve del cambio"
git push -u origin feature/nombre-corto-del-cambio
```

Posteriormente se debe abrir Pull Request hacia `dev`.

Cuando `dev` esté validada, se debe abrir Pull Request hacia `main`.

---

## 22. Buenas prácticas operativas

* Ejecutar siempre desde la raíz del proyecto.
* No modificar manualmente archivos generados en `data/processed`.
* No usar como insumo un archivo mensual de otro período.
* Validar la plantilla MA antes de ejecutar el MA.
* Validar la existencia de factores de pérdidas antes de ejecutar el paso correspondiente.
* Mantener los nombres de archivos exactamente como los espera la configuración.
* Revisar los manifests ante cualquier diferencia relevante.
* No subir archivos pesados al repositorio.
* No versionar datos mensuales operativos.
* Documentar cualquier cambio metodológico en `docs/`.

---

## 23. Estado actual

El proyecto cuenta con flujo implementado para:

* cálculo MA;
* cálculo DVC;
* generación de reportes Excel;
* generación de archivos técnicos CSV;
* generación de manifests y resúmenes JSON;
* estructura mensual por período;
* separación entre código, insumos y resultados.

---

## 24. Contacto interno

Repositorio desarrollado para uso interno del Coordinador Eléctrico Nacional en el contexto del procesamiento mensual de la Licitación 2025/02.
