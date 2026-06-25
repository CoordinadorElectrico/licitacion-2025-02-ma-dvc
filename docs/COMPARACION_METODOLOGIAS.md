# Comparación metodológica — Legacy horario vs cálculo quinceminutal operacional

## 1. Propósito

Este documento define el procedimiento para comparar la metodología legacy horaria `v0.1.0` contra la metodología productiva `v0.3.0`.

La comparación debe cuantificar, explicar y auditar el impacto de cambiar la secuencia de cálculo desde:

```text
promediar primero → valorizar después
````

hacia:

```text
valorizar primero → agregar después
```

Además, desde `v0.3.0`, la comparación debe respetar calendario operacional:

```text
comparar por fecha_operacional + hora_operacional
```

No debe asumir 24 horas por día ni 720 horas por mes.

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
* si hay horas faltantes en baseline o en resultado nuevo;
* si el calendario operacional fue tratado correctamente;
* si el cambio metodológico es material para el período analizado.

---

## 3. Línea base legacy

La línea base legacy corresponde a resultados generados antes de la refactorización quinceminutal.

Carpeta local recomendada:

```text
_comparaciones/baseline_v0.1.0/
```

Esta carpeta debe contener una copia de resultados generados con metodología horaria inicial:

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

### 5.1 MA legacy

```text
_comparaciones/baseline_v0.1.0/data/processed/YYYYMM/ma/mai/mai_1h__z2__YYYYMM.csv
_comparaciones/baseline_v0.1.0/data/processed/YYYYMM/ma/mai/mai_1h__z3__YYYYMM.csv
```

También se aceptan rutas legacy alternativas definidas por la herramienta de comparación.

### 5.2 DVC legacy

```text
_comparaciones/baseline_v0.1.0/reports/dvc/YYYYMM/dvc_horario__YYYYMM.csv
_comparaciones/baseline_v0.1.0/reports/dvc/YYYYMM/dvc_resumen__YYYYMM.json
```

### 5.3 Reportes legacy

```text
_comparaciones/baseline_v0.1.0/reports/ma/YYYYMM/
_comparaciones/baseline_v0.1.0/reports/dvc/YYYYMM/
```

---

## 6. Archivos nuevos a comparar

Para cada período `YYYYMM`, los archivos esperados bajo metodología `v0.3.0` son:

### 6.1 MA quinceminutal

```text
data/processed/YYYYMM/ma/mai_15min/mai_15min__z2__YYYYMM.csv
data/processed/YYYYMM/ma/mai_15min/mai_15min__z3__YYYYMM.csv
```

### 6.2 Energía equivalente quinceminutal

```text
data/processed/YYYYMM/dvc/pto_compra_15min/energia_pto_compra_15min__z2__YYYYMM.csv
data/processed/YYYYMM/dvc/pto_compra_15min/energia_pto_compra_15min__z3__YYYYMM.csv
```

### 6.3 DVC quinceminutal y horario consolidado

```text
reports/dvc/YYYYMM/dvc_15min__YYYYMM.csv
reports/dvc/YYYYMM/dvc_horario__YYYYMM.csv
reports/dvc/YYYYMM/dvc_resumen__YYYYMM.json
```

---

## 7. Herramienta de comparación

La comparación se ejecuta con:

```text
src/licitacion_2025_02/validation/comparar_metodologias_ma_dvc.py
```

Ejemplo:

```bat
python src\licitacion_2025_02\validation\comparar_metodologias_ma_dvc.py --periodo 2026-02 --baseline _comparaciones\baseline_v0.1.0 --actual .
```

El script debe:

* leer baseline legacy;
* leer resultados productivos actuales;
* comparar por zona;
* comparar por día;
* comparar por hora operacional;
* comparar por mes;
* diagnosticar cambios de banda intrahora;
* diagnosticar calendario operacional;
* generar salidas reproducibles.

---

## 8. Regla de alineación horaria

La comparación horaria debe alinear por:

```text
fecha_operacional + hora_operacional
```

No debe alinear por:

```text
timestamp_intervalo
fecha_hora calendario
hora correlativa fija de 720 horas
```

Cuando una baseline legacy no contenga campos operacionales, la herramienta puede inferirlos como compatibilidad, pero debe declarar esa inferencia en las validaciones.

---

## 9. Calendario operacional en comparación

La comparación debe diagnosticar:

```text
cantidad de horas operacionales
cantidad de intervalos 15min
distribución de días de 23/24/25 horas
horas faltantes en baseline
horas faltantes en metodología nueva
cuartos de hora incompletos
```

Casos esperados:

```text
Enero 2026:      744 horas.
Febrero 2026:    672 horas.
Marzo 2026:      744 horas.
Abril 2026:      721 horas.
Septiembre 2026: 719 horas.
```

---

## 10. Salidas esperadas de comparación

Para cada período `YYYYMM`, la comparación debe generar:

```text
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM.xlsx
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM.csv
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM__resumen.json
reports/validation/YYYYMM/diagnostico_bandas_intrahora__YYYYMM.csv
reports/validation/YYYYMM/diagnostico_calendario_operacional__YYYYMM.csv
```

Estas salidas no deben versionarse en Git.

---

## 11. Comparación mensual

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

horas_operacionales_comparadas
horas_faltantes_legacy
horas_faltantes_nuevo
day_hour_distribution
```

La diferencia porcentual debe calcularse con una regla robusta para evitar división por cero. Si el denominador legacy es cero, la diferencia porcentual debe quedar vacía o como `no_aplica`.

---

## 12. Comparación horaria

La comparación horaria debe contener, como mínimo:

```text
fecha_operacional
hora_operacional
hora_mes_operacional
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

## 13. Diagnóstico intrahorario

Para explicar diferencias, se debe generar un diagnóstico por hora operacional y zona con los cuatro intervalos quinceminutales.

Columnas recomendadas:

```text
fecha_operacional
hora_operacional
hora_mes_operacional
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

cmg_promedio_legacy
mai_legacy
mai_eq_15min

dvc_legacy_usd
dvc_15min_usd
delta_dvc_usd

flag_cambio_banda_intrahora
cuartos_observados
```

La variable de cambio de banda debe marcar si dentro de una misma hora existen dos o más bandas distintas del MA.

---

## 14. Diagnóstico de calendario

El diagnóstico de calendario debe reportar:

```text
scope_name
unique_operational_hours
unique_operational_15min_intervals
day_count
day_hour_distribution
day_profile_counts
missing_quarter_count
expected_operational_hours
expected_15min_intervals
validation_status
validation_issues
```

Para abril 2026 debe observarse:

```text
day_hour_distribution = {"24": 29, "25": 1}
```

Para septiembre 2026 debe observarse:

```text
day_hour_distribution = {"23": 1, "24": 29}
```

---

## 15. Métricas mínimas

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
horas_faltantes_legacy
horas_faltantes_nuevo
horas_con_delta_distinto_de_cero
horas_con_delta_material
horas_con_cambio_banda_intrahora
horas_con_energia_equivalente_cero

max_delta_horario_abs_usd
p95_delta_horario_abs_usd
promedio_delta_horario_abs_usd

calendar_model
hourly_join_key
day_hour_distribution
```

---

## 16. Umbrales de materialidad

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

Estos valores son parámetros de análisis, no criterios regulatorios automáticos.

---

## 17. Interpretación de diferencias

Las diferencias entre metodología legacy y metodología quinceminutal pueden originarse por:

1. No linealidad del MA.
2. Promedio simple del CMg.
3. Variación intrahoraria de energía.
4. Efectos combinados entre CMg, bandas y energía.
5. Convenciones de signo o unidad.
6. Diferencias de calendario operacional si la baseline no representa hora 25 o hora faltante.

La comparación debe distinguir cambios metodológicos reales de errores de implementación.

---

## 18. Criterios de aceptación de la comparación

La comparación se considera técnicamente aceptable si:

* lee correctamente baseline y resultados nuevos;
* compara el mismo período;
* compara las mismas zonas;
* alinea por `fecha_operacional + hora_operacional`;
* no asume 24 horas por día;
* no asume 720 horas por mes;
* reporta diferencias absolutas y relativas;
* identifica horas con cambio de banda intrahora;
* diagnostica días de 23, 24 o 25 horas;
* produce resumen mensual;
* permite reproducir la comparación con un solo comando.

---

## 19. Períodos recomendados de validación

Para validar regresión de meses normales:

```text
202601
202602
202603
```

Para validar hora adicional:

```text
202604
```

Para validar hora faltante:

```text
202609
```

---

## 20. Procedimiento de validación mensual

Para cada mes con baseline disponible:

1. Ejecutar metodología nueva.
2. Confirmar que las salidas 15min existen.
3. Confirmar que las salidas horarias consolidadas existen.
4. Confirmar cantidad de horas operacionales esperadas.
5. Ejecutar comparación metodológica.
6. Revisar resumen JSON.
7. Revisar horas con mayor diferencia.
8. Revisar diagnóstico de bandas intrahora.
9. Revisar diagnóstico de calendario operacional.
10. Documentar conclusión del mes.

---

## 21. Revisión esperada del Excel de comparación

El archivo:

```text
reports/validation/YYYYMM/comparacion_metodologias__YYYYMM.xlsx
```

Debe contener:

```text
Resumen
Comparacion_Horaria
Diferencias_Zona
Diferencias_Dia
MA_Comparacion
Diagnostico_Bandas
Calendario
Validaciones
```

Descripción:

* `Resumen`: métricas mensuales principales.
* `Comparacion_Horaria`: comparación hora operacional a hora operacional.
* `Diferencias_Zona`: diferencias agregadas por zona.
* `Diferencias_Dia`: diferencias agregadas por fecha operacional.
* `MA_Comparacion`: comparación de MA legacy versus MA equivalente.
* `Diagnostico_Bandas`: detalle de cambios de banda intrahora.
* `Calendario`: diagnóstico de horas, intervalos y días de 23/24/25 horas.
* `Validaciones`: estado de insumos y controles.

---

## 22. Uso de baseline

La carpeta baseline debe tratarse como una fotografía local de resultados históricos.

No debe modificarse manualmente después de creada.

Si se necesita regenerar una baseline, debe hacerse en una carpeta nueva, por ejemplo:

```text
_comparaciones/baseline_v0.1.0_recalculada_YYYYMMDD/
```

Esto evita perder la referencia original usada para explicar los cambios.

---

## 23. Reglas de resguardo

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

La herramienta de comparación pertenece al repositorio. Sus resultados no.

---

## 24. Conclusión

La comparación metodológica es parte esencial de la refactorización. No basta con implementar la nueva metodología: se debe cuantificar y explicar su impacto respecto de la línea base `v0.1.0`.

Desde `v0.3.0`, la comparación también debe probar que el calendario operacional fue tratado correctamente, especialmente en abril y septiembre.

La comparación debe demostrar que el cambio metodológico preserva consistencia económica, trazabilidad temporal y robustez operacional frente a meses con cantidad variable de horas.

