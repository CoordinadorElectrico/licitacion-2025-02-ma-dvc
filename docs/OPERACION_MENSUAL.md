# Operación mensual — Licitación 2025/02 MA/DVC

Este documento describe el procedimiento operativo mensual para ejecutar el cálculo del MA y la DVC de la Licitación 2025/02 bajo la metodología quinceminutal.

La regla operativa principal es:

```text
valorizar a 15 minutos y consolidar después
```

---

## 1. Preparación inicial

Ejecutar siempre desde la raíz del repositorio.

```bat
cd /d "C:\Trabajo\licitacion-2025-02-ma-dvc"
.venv\Scripts\activate
```

Verificar versión de Python:

```bat
python --version
```

Verificar estado Git antes de operar:

```bat
git status
```

No debe haber cambios de código pendientes antes de iniciar una corrida mensual productiva.

---

## 2. Convención de período

Los scripts aceptan:

```text
YYYY-MM
YYYYMM
YYMM
```

Formato recomendado:

```bat
--periodo YYYY-MM
```

Ejemplo:

```bat
--periodo 2026-02
```

---

## 3. Checklist mensual

Antes de ejecutar, verificar que existan los insumos del período.

Para el ejemplo `2026-02`:

### 3.1 CMg 15min

```text
data/raw/202602/cmg/cmg2602_15min_formateado.csv
```

### 3.2 Balances valorizados

```text
data/raw/202602/balance/Medidas_Valorizadas_15min_Norte Distribución.csv
data/raw/202602/balance/Medidas_Valorizadas_15min_Sur Distribución.csv
```

### 3.3 Asignación DX

```text
inputs/monthly/202602/dvc/asignacion_dx/Asignacion DX 2602Def.csv
```

### 3.4 Modulación por punto de compra

```text
inputs/monthly/202602/dvc/modulacion/modulacion_puntos_compra__202602.csv
```

### 3.5 Insumos semestrales

```text
inputs/semester/2026S1/dvc/factores_referenciacion/
inputs/semester/2026S1/dvc/diccionario_barras_retiro/
inputs/semester/2026S1/dvc/puntos_compra/
```

### 3.6 Insumos anuales

```text
inputs/annual/2026/dvc/perdidas_zonales/
inputs/annual/2026/dvc/restricciones_cge/
```

---

## 4. Flujo mensual productivo

El flujo mensual oficial bajo metodología `v0.2.0` es:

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

## 5. Ejecución MA quinceminutal

### 5.1 Verificar plantilla MA

Revisar manualmente:

```text
templates/ma/MA_Licitacion2025_02_template.xlsx
```

Validar:

```text
Índices CNE
Precio
parámetros de mecanismo
barras de oferta
fórmulas internas
```

### 5.2 Ejecutar pipeline MA

```bat
python src\licitacion_2025_02\pipelines\procesar_cmg_pipeline.py --periodo 2026-02
```

El pipeline productivo debe ejecutar:

```text
extraer_cmg_barras.py
calcular_mai_15min.py
generar_reporte_ma_excel.py
```

### 5.3 Verificar salidas MA

```bat
dir data\processed\202602\ma\15min
dir data\processed\202602\ma\mai_15min
dir reports\ma\202602
```

Archivos esperados:

```text
data/processed/202602/ma/mai_15min/mai_15min__z2__202602.csv
data/processed/202602/ma/mai_15min/mai_15min__z3__202602.csv
reports/ma/202602/MA_Licitacion2025_02__2602.xlsx
reports/ma/202602/MA_Licitacion2025_02__2602__manifest.json
```

---

## 6. Ejecución DVC quinceminutal

### 6.1 Extraer retiros 15min

```bat
python src\licitacion_2025_02\steps\extraer_retiros_licitacion_15min.py --periodo 2026-02
```

Verificar:

```bat
dir data\processed\202602\dvc\retiros
```

Salida principal:

```text
data/processed/202602/dvc/retiros/retiros_licitacion_15min__202602.csv
```

---

### 6.2 Calcular factores de asignación DX

```bat
python src\licitacion_2025_02\steps\calcular_factores_asignacion_dx.py --periodo 2026-02
```

Verificar:

```bat
dir data\processed\202602\dvc\asignacion
```

Salida principal:

```text
data/processed/202602/dvc/asignacion/factores_asignacion_dx__202602.csv
```

Revisar en el resumen:

```text
propietarios_directos
propietarios_asignacion_dx
grupbalance_sin_denominador
factor_min
factor_max
```

---

### 6.3 Construir retiros asignados 15min

```bat
python src\licitacion_2025_02\steps\construir_retiros_asignados_15min.py --periodo 2026-02
```

Verificar:

```bat
dir data\processed\202602\dvc\retiros_asignados_15min
```

Salidas esperadas:

```text
retiros_asignados_15min__z2__202602.csv
retiros_asignados_15min__z3__202602.csv
retiros_asignados_15min__202602__resumen.json
retiros_asignados_15min__202602__manifest.json
```

---

### 6.4 Normalizar FR semestrales

```bat
python src\licitacion_2025_02\steps\normalizar_tablas_fr_semestrales.py --periodo 2026-02
```

Verificar:

```bat
dir data\staging\202602\dvc\reference
```

Salida principal:

```text
fr_normalizados__2026S1.csv
```

---

### 6.5 Extraer pérdidas mensuales

```bat
python src\licitacion_2025_02\steps\extraer_factor_perdidas_mensual.py --periodo 2026-02
```

Verificar:

```bat
dir data\staging\202602\dvc\reference
```

Salida principal:

```text
factores_perdidas__202602.csv
```

---

### 6.6 Construir energía en punto de compra 15min

```bat
python src\licitacion_2025_02\steps\construir_energia_punto_compra_15min.py --periodo 2026-02
```

Verificar:

```bat
dir data\processed\202602\dvc\pto_compra_15min
```

Salidas esperadas:

```text
energia_pto_compra_15min__z2__202602.csv
energia_pto_compra_15min__z3__202602.csv
energia_pto_compra_15min__202602__detalle_auditoria.csv
energia_pto_compra_15min__202602__fr_ajustados_cge.csv
energia_pto_compra_15min__202602__barras_retiro_sin_fr.csv
energia_pto_compra_15min__202602__resumen.json
energia_pto_compra_15min__202602__manifest.json
```

---

### 6.7 Generar reporte DVC

```bat
python src\licitacion_2025_02\steps\generar_reporte_dvc_excel.py --periodo 2026-02
```

Verificar:

```bat
dir reports\dvc\202602
```

Salidas esperadas:

```text
DVC_Licitacion2025_02__202602.xlsx
dvc_15min__202602.csv
dvc_horario__202602.csv
dvc_resumen__202602.json
DVC_Licitacion2025_02__202602__manifest.json
```

---

## 7. Comparación metodológica

La comparación debe ejecutarse cuando exista baseline `v0.1.0`.

Carpeta esperada:

```text
_comparaciones/baseline_v0.1.0/
```

Ejecutar:

```bat
python src\licitacion_2025_02\validation\comparar_metodologias_ma_dvc.py --periodo 2026-02 --baseline _comparaciones\baseline_v0.1.0 --actual .
```

Verificar:

```bat
dir reports\validation\202602
```

Salidas esperadas:

```text
comparacion_metodologias__202602.xlsx
comparacion_metodologias__202602.csv
comparacion_metodologias__202602__resumen.json
diagnostico_bandas_intrahora__202602.csv
```

---

## 8. Revisión de manifests

Revisar especialmente:

```text
reports/ma/YYYYMM/*manifest.json
reports/dvc/YYYYMM/*manifest.json
reports/validation/YYYYMM/*resumen.json
```

Validar que el DVC declare:

```text
metodologia_calculo = 15min_valoriza_luego_agrega
granularidad_fuente = 15min
granularidad_calculo = 15min
granularidad_reporte = 1h
```

Validar que `dvc_horario__YYYYMM.csv` sea consolidación posterior, no cálculo horario directo.

---

## 9. Scripts legacy

Los siguientes scripts se conservan para trazabilidad y comparación:

```text
src/licitacion_2025_02/steps/agregar_cmg_a_horario.py
src/licitacion_2025_02/steps/construir_retiros_asignados_1h.py
src/licitacion_2025_02/steps/construir_energia_punto_compra_1h.py
```

No deben alimentar el flujo productivo mensual `v0.2.0`.

---

## 10. Criterio de aprobación

El reporte mensual puede aprobarse cuando:

1. el MA se ejecutó sin errores;
2. existen `mai_15min__z2` y `mai_15min__z3`;
3. los retiros asignados 15min existen para Z2 y Z3;
4. la energía punto compra 15min existe para Z2 y Z3;
5. el DVC final generó Excel, CSV 15min, CSV horario, resumen y manifest;
6. el manifest declara la metodología correcta;
7. la comparación metodológica fue ejecutada, si existe baseline;
8. no hay incidencias críticas sin explicación;
9. los archivos de auditoría fueron revisados;
10. el responsable técnico aprueba el resultado.

---

## 11. Comandos completos de corrida mensual

Para febrero 2026:

```bat
cd /d "C:\Trabajo\licitacion-2025-02-ma-dvc"
.venv\Scripts\activate

python src\licitacion_2025_02\pipelines\procesar_cmg_pipeline.py --periodo 2026-02

python src\licitacion_2025_02\steps\extraer_retiros_licitacion_15min.py --periodo 2026-02
python src\licitacion_2025_02\steps\calcular_factores_asignacion_dx.py --periodo 2026-02
python src\licitacion_2025_02\steps\construir_retiros_asignados_15min.py --periodo 2026-02
python src\licitacion_2025_02\steps\normalizar_tablas_fr_semestrales.py --periodo 2026-02
python src\licitacion_2025_02\steps\extraer_factor_perdidas_mensual.py --periodo 2026-02
python src\licitacion_2025_02\steps\construir_energia_punto_compra_15min.py --periodo 2026-02
python src\licitacion_2025_02\steps\generar_reporte_dvc_excel.py --periodo 2026-02

python src\licitacion_2025_02\validation\comparar_metodologias_ma_dvc.py --periodo 2026-02 --baseline _comparaciones\baseline_v0.1.0 --actual .
```

---

## 12. Errores frecuentes

### 12.1 Falta archivo mensual

Revisar:

```text
inputs/monthly/YYYYMM/
data/raw/YYYYMM/
```

### 12.2 Falta modulación para una barra

Revisar:

```text
inputs/monthly/YYYYMM/dvc/modulacion/modulacion_puntos_compra__YYYYMM.csv
```

### 12.3 Barras de retiro sin FR

Revisar:

```text
data/processed/YYYYMM/dvc/pto_compra_15min/energia_pto_compra_15min__YYYYMM__barras_retiro_sin_fr.csv
```

### 12.4 Factor de pérdidas no encontrado

Revisar:

```text
data/staging/YYYYMM/dvc/reference/factores_perdidas__YYYYMM.csv
```

### 12.5 MAi 15min no calza con energía 15min

Revisar timestamps, hora correlativa y cuarto de hora en:

```text
data/processed/YYYYMM/ma/mai_15min/
data/processed/YYYYMM/dvc/pto_compra_15min/
```

---

## 13. Cierre Git

Los resultados mensuales no se versionan.

Antes de commitear:

```bat
git status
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

Commit documental típico:

```bat
git add README.md docs
git commit -m "docs: actualiza operación mensual para cálculo quinceminutal"
git push
```