# Comparación metodológica — Legacy horario vs cálculo quinceminutal

## 1. Propósito

Este documento define el procedimiento para comparar la metodología legacy horaria de la versión `v0.1.0` contra la metodología objetivo quinceminutal definida para la versión `v0.2.0`.

La comparación debe permitir cuantificar, explicar y auditar el impacto de cambiar la secuencia de cálculo desde:

```text
promediar primero → valorizar después
```

hacia:

```text
valorizar primero → agregar después
```

---

## 2. Principio de comparación

La comparación no debe realizarse manualmente revisando solo los Excel finales. Debe ejecutarse mediante archivos técnicos reproducibles y salidas de validación específicas.

La comparación debe responder, como mínimo:

* cuánto cambia el DVC mensual;
* cuánto cambia por zona;
* qué horas explican la mayor parte de la diferencia;
* si existen cambios de banda intrahora;
* si la diferencia se explica por no linealidad del MA;
* si existe efecto adicional por variación intrahoraria de energía;
* cuál es el MA horario equivalente bajo la nueva metodología;
* si el cambio metodológico es material para el período analizado.

---

## 3. Línea base legacy

La línea base legacy corresponde a los resultados generados antes de la refactorización quinceminutal.

La carpeta local recomendada es:

```text
_comparaciones/baseline_v0.1.0/
```

Esta carpeta debe contener una copia de los resultados actuales generados con la metodología horaria inicial:

```text
_comparaciones/baseline_v0.1.0/reports/
_comparaciones/baseline_v0.1.0/data/processed/
_comparaciones/baseline_v0.1.0/data/staging/
```

Esta carpeta no debe versionarse en Git.

---

## 4. Creación de baseline

Desde la raíz del proyecto:

```bat
cd /d "C:\Trabajo\licitacion-2025-02-ma-dvc"
```

Crear carpeta de comparación:

```bat
mkdir _comparaciones 2>nul
mkdir _comparaciones\baseline_v0.1.0 2>nul
```

Copiar resultados legacy:

```bat
robocopy reports _comparaciones\baseline_v0.1.0\reports /E
robocopy data\processed _comparaciones\baseline_v0.1.0\data\processed /E
robocopy data\staging _comparaciones\baseline_v0.1.0\data\staging /E
```

La carpeta esperada debe contener, al menos:

```text
_comparaciones/baseline_v0.1.0/reports/ma/
_comparaciones/baseline_v0.1.0/reports/dvc/
_comparaciones/baseline_v0.1.0/data/processed/
_comparaciones/baseline_v0.1.0/data/staging/
```

---

## 5. Archivos legacy a comparar

Para cada período `YYYYMM`, los principales archivos legacy son:

### MA legacy

```text
_comparaciones/baseline_v0.1.0/data/processed/YYYYMM/ma/mai/mai_1h__z2__YYYYMM.csv
_comparaciones/baseline_v0.1.0/data/processed/YYYYMM/ma/mai/mai_1h__z3__YYYYMM.csv
```

### DVC legacy

```text
_comparaciones/baseline_v0.1.0/reports/dvc/YYYYMM/dvc_horario__YYYYMM.csv
_comparaciones/baseline_v0.1.0/reports/dvc/YYYYMM/dvc_resumen__YYYYMM.json
```

### Reportes legacy

```text
_comparaciones/baseline_v0.1.0/reports/ma/YYYYMM/
_comparaciones/baseline_v0.1.0/reports/dvc/YYYYMM/
```

---

## 6. Archivos nuevos a comparar

Para cada período `YYYYMM`, los archivos esperados bajo metodología quinceminutal son:

### MA quinceminutal

```text
data/processed/YYYYMM/ma/mai_15min/mai_15min__z2__YYYYMM.csv
data/processed/YYYYMM/ma/mai_15min/mai_15min__z3__YYYYMM.csv
```

### Energía equivalente quinceminutal

```text
data/processed/YYYYMM/dvc/pto_compra_15min/energia_pto_compra_15min__z2__YYYYMM.csv
data/processed/YYYYMM/dvc/pto_compra_15min/energia_pto_compra_15min__z3__YYYYMM.csv
```

### DVC quinceminutal y horario consolidado

```text
reports/dvc/YYYYMM/dvc_15min__YYYYMM.csv
reports/dvc/YYYYMM/dvc_horario__YYYYMM.csv
reports/dvc/YYYYMM/dvc_resumen__YYYYMM.json
```

---

## 7. Herramienta de comparación esperada

La comparación debe implementarse mediante un script específico:

```text
src/licitacion_2025_02/validation/comparar_metodologias_ma_dvc.py
```

Ejemplo de ejecución:

```bat
python src\licitacion_2025_02\validation\comparar_metodologias_ma_dvc.py --periodo 2026-02 --baseline _comparaciones\baseline_v0.1.0 --actual .
```

El script debe leer la línea base legacy y los resultados nuevos, comparar por zona, hora y mes, y generar salidas de validación.

---

## 8. Salidas esperadas de comparación

Para cada período `YYYYMM`, la comparación debe generar:

```text
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM.xlsx
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM.csv
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM__resumen.json
reports/validation/YYYYMM/diagnostico_bandas_intrahora__YYYYMM.csv
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM__manifest.json
```

Estas salidas no deben versionarse en Git.

---

## 9. Comparación mensual

El resumen mensual debe contener, como mínimo:

```text
periodo
DVC_total_legacy_usd
DVC_total_15min_usd
delta_DVC_total_usd
delta_DVC_total_pct

DVC_z2_legacy_usd
DVC_z2_15min_usd
delta_DVC_z2_usd
delta_DVC_z2_pct

DVC_z3_legacy_usd
DVC_z3_15min_usd
delta_DVC_z3_usd
delta_DVC_z3_pct
```

La diferencia porcentual debe calcularse con una regla robusta para evitar división por cero. Si el denominador legacy es cero, la diferencia porcentual debe quedar como `null`, vacío o `no_aplica`.

---

## 10. Comparación horaria

La comparación horaria debe contener, como mínimo:

```text
fecha
hora
zona

dvc_legacy_usd
dvc_15min_usd
delta_dvc_usd
delta_dvc_abs_usd
delta_dvc_pct

energia_eq_legacy_mwh
energia_eq_15min_mwh
delta_energia_eq_mwh

mai_legacy_usd_mwh
mai_eq_15min_usd_mwh
delta_mai_usd_mwh
```

La comparación horaria permite identificar las horas que concentran la diferencia económica.

---

## 11. Diagnóstico intrahorario

Para explicar diferencias, se debe generar un diagnóstico por hora y zona con los cuatro intervalos quinceminutales.

Columnas recomendadas:

```text
fecha
hora
zona

cmg_q1
cmg_q2
cmg_q3
cmg_q4

banda_q1
banda_q2
banda_q3
banda_q4

mai_q1
mai_q2
mai_q3
mai_q4

energia_eq_q1_mwh
energia_eq_q2_mwh
energia_eq_q3_mwh
energia_eq_q4_mwh

dvc_q1_usd
dvc_q2_usd
dvc_q3_usd
dvc_q4_usd

cmg_promedio_legacy
mai_legacy
mai_eq_15min

dvc_legacy_usd
dvc_15min_usd
delta_dvc_usd

flag_cambio_banda_intrahora
flag_delta_material
```

La variable `flag_cambio_banda_intrahora` debe marcar si dentro de una misma hora existen dos o más bandas distintas del MA.

---

## 12. Métricas mínimas

El resumen JSON debe contener, como mínimo:

```text
periodo
created_at_utc
metodologia_baseline
metodologia_actual

dvc_total_legacy_usd
dvc_total_15min_usd
delta_total_usd
delta_total_pct

dvc_z2_legacy_usd
dvc_z2_15min_usd
delta_z2_usd
delta_z2_pct

dvc_z3_legacy_usd
dvc_z3_15min_usd
delta_z3_usd
delta_z3_pct

horas_comparadas
horas_con_delta_distinto_de_cero
horas_con_delta_material
horas_con_cambio_banda_intrahora
horas_con_energia_equivalente_cero

max_delta_horario_abs_usd
p95_delta_horario_abs_usd
promedio_delta_horario_abs_usd
```

---

## 13. Umbrales de materialidad

Los umbrales deben definirse en configuración o en el script de comparación.

Criterios sugeridos:

```text
delta_horario_material_abs_usd
delta_mensual_material_abs_usd
delta_mensual_material_pct
```

Ejemplo conceptual:

```text
delta_horario_material_abs_usd = 100
delta_mensual_material_abs_usd = 1000
delta_mensual_material_pct = 0.01
```

Estos valores deben tratarse como parámetros de análisis, no como criterio regulatorio automático.

---

## 14. Interpretación de diferencias

Las diferencias entre la metodología legacy y la metodología quinceminutal pueden originarse principalmente por:

1. **No linealidad del MA**: los cuatro intervalos de una hora pueden caer en tramos distintos.
2. **Promedio simple del CMg**: el promedio horario puede no representar la exposición económica efectiva.
3. **Variación intrahoraria de energía**: la energía puede no distribuirse uniformemente entre los intervalos.
4. **Efectos combinados**: diferencias de CMg, bandas y energía pueden actuar simultáneamente.
5. **Convenciones de signo o unidad**: cualquier cambio en la conversión de kWh a MWh o en el tratamiento del signo debe quedar aislado y documentado.

La comparación debe distinguir cambios metodológicos reales de errores de implementación.

---

## 15. Criterios de aceptación de la comparación

La comparación se considera técnicamente aceptable si:

* lee correctamente baseline y resultados nuevos;
* compara los mismos períodos;
* compara las mismas zonas;
* alinea correctamente fecha, hora e intervalo;
* reporta diferencias absolutas y relativas;
* identifica horas con cambio de banda intrahora;
* produce resumen mensual;
* genera manifest con rutas de entrada y salida;
* permite reproducir la comparación con un solo comando.

---

## 16. Períodos recomendados de validación

Para la primera validación de la metodología quinceminutal se recomienda usar:

```text
202601
202602
```

Estos períodos tienen baseline MA y DVC disponible.

También puede usarse:

```text
202603
```

solo para validación del bloque MA, mientras no exista DVC completo del mes.

---

## 17. Procedimiento de validación mensual

Para cada mes con baseline disponible:

1. Ejecutar metodología nueva.
2. Confirmar que las salidas 15min existen.
3. Confirmar que las salidas horarias consolidadas existen.
4. Ejecutar comparación metodológica.
5. Revisar resumen JSON.
6. Revisar las horas con mayor diferencia.
7. Revisar diagnóstico de bandas intrahora.
8. Revisar si la diferencia mensual es material.
9. Documentar conclusión del mes.

---

## 18. Revisión esperada del Excel de comparación

El archivo:

```text
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM.xlsx
```

Debe contener, idealmente:

```text
Resumen
Comparacion_Horaria
Comparacion_Zona
Top_Deltas
Diagnostico_Bandas
Parametros
Manifest
```

Descripción:

* `Resumen`: métricas mensuales principales.
* `Comparacion_Horaria`: comparación hora a hora.
* `Comparacion_Zona`: diferencias agregadas por zona.
* `Top_Deltas`: horas con mayor diferencia absoluta.
* `Diagnostico_Bandas`: detalle de cambios de banda intrahora.
* `Parametros`: parámetros de metodología y tolerancias.
* `Manifest`: rutas, fecha de ejecución y archivos usados.

---

## 19. Uso de baseline

La carpeta baseline debe tratarse como una fotografía local de resultados históricos.

No debe modificarse manualmente después de creada.

Si se necesita regenerar una baseline, debe hacerse en una carpeta nueva, por ejemplo:

```text
_comparaciones/baseline_v0.1.0_recalculada_YYYYMMDD/
```

Esto evita perder la referencia original usada para explicar los cambios.

---

## 20. Reglas de resguardo

No versionar:

```text
_comparaciones/
reports/validation/
data/processed/
data/staging/
reports/
```

Sí versionar:

```text
docs/COMPARACION_METODOLOGIAS.md
src/licitacion_2025_02/validation/
config/
```

La herramienta de comparación sí pertenece al repositorio. Sus resultados no.

---

## 21. Conclusión

La comparación metodológica es parte esencial de la refactorización. No basta con implementar la nueva metodología: se debe cuantificar y explicar su impacto respecto de la línea base `v0.1.0`.

La comparación debe permitir demostrar que el cambio no es cosmético ni meramente técnico, sino una corrección metodológica orientada a preservar la consistencia económica del cálculo cuando los insumos fuente están disponibles a resolución quinceminutal.
