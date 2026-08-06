# Operación mensual — Licitación 2025/02 MA/DVC

Este documento describe el procedimiento operativo mensual para ejecutar el cálculo del MA y la DVC de la Licitación 2025/02 bajo el motor en desarrollo de `v0.4.0`.

La regla operativa principal es:

```text
valorizar a 15 minutos y consolidar después
````

La regla de calendario operacional es:

```text
usar intervalo_operacional como clave primaria de cruce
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

## 3. Checklist mensual de insumos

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

La modulación se selecciona automáticamente por vigencia desde:

```text
config/references/modulation.toml
inputs/reference/modulation/
```

No se debe copiar una tabla de modulación a la carpeta mensual. Antes de operar, verificar:

```bat
ma-dvc config check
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

### 3.7 Configuración contractual y calendario

```text
config/contracts/licitacion_2025_02.toml
config/calendar/exceptions.toml
config/references/cpi.toml
config/references/modulation.toml
```

Validar integralmente:

```bat
ma-dvc config check
```

---

## 4. Calendario operacional

El cálculo productivo `v0.3.0` utiliza calendario operacional.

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

La clave principal de cruce es:

```text
intervalo_operacional
```

No usar como clave primaria:

```text
timestamp_intervalo
fecha_hora calendario
```

---

## 5. Meses con cambio de hora

Para 2026:

```text
Abril 2026:
  721 horas operacionales.
  2884 intervalos 15min por zona.
  2026-04-04 tiene hora_operacional 25.

Septiembre 2026:
  719 horas operacionales.
  2876 intervalos 15min por zona.
  2026-09-06 tiene 23 horas operacionales.
```

En abril, la hora 25 no debe mezclarse con la hora 1 del día siguiente.

En septiembre, no debe crearse una hora sintética para completar 24 horas.

---

## 6. Flujo mensual productivo

El flujo mensual productivo en `v0.4.0` es:

```text
1. Verificar insumos CMg 15min.
2. Verificar plantilla MA e índices.
3. Ejecutar MA quinceminutal.
4. Verificar MAi 15min y calendario operacional.
5. Verificar balances valorizados.
6. Ejecutar extracción retiros 15min.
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

## 7. Ejecución MA quinceminutal

Desde la Fase 5, `PrecioEnergía`, `PCi` y `MAi` se calculan en Python puro con precisión decimal. Microsoft Excel no es requerido para calcular ni para generar las salidas productivas; su uso queda limitado a un control opcional independiente.

### 7.1 Verificar plantilla MA

Revisar manualmente:

```text
templates/ma/MA_Licitacion2025_02_template.xlsx
```

La plantilla se revisa como artefacto de reporte y control. Los CPI, parámetros contractuales, puntos de oferta y umbrales productivos provienen de la configuración tipada y de `inputs/reference/`.

Validar:

```text
formato del reporte
hojas esperadas
fórmulas históricas de control opcional
ausencia de errores de presentación
```

### 7.2 Ejecutar pipeline MA

```bat
python src\licitacion_2025_02\pipelines\procesar_cmg_pipeline.py --periodo 2026-02
```

El pipeline productivo ejecuta:

```text
extraer_cmg_barras.py
calcular_mai_15min.py       → motor contractual Python
generar_reporte_ma_excel.py → reporte desde resultados Python
```

### 7.3 Verificar salidas MA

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

### 7.4 Validar calendario MAi

Ejemplo para abril:

```bat
python -c "import csv; p=r'data\processed\202604\ma\mai_15min\mai_15min__z2__202604.csv'; f=open(p,encoding='utf-8-sig',newline=''); r=csv.DictReader(f,delimiter=';'); rows=list(r); print(len(rows)); print(len({x['intervalo_operacional'] for x in rows})); print(len([x for x in rows if x.get('fecha_operacional')=='2026-04-04' and x.get('hora_operacional')=='25']))"
```

Esperado:

```text
2884
2884
4
```

---

### 7.5 Control opcional Excel/Python

En Windows con Microsoft Excel instalado, puede ejecutarse un control independiente:

```bat
ma-dvc validate excel-ma 2026-02
```

Este comando compara las fórmulas históricas de la plantilla contra el motor Python. No alimenta la corrida productiva y no es requisito para calcular MA o DVC.

### 7.6 Schema MAi canónico

Las salidas MAi cumplen:

```text
ma_interval@2.0.0
```

Comienzan con:

```text
schema_version;artifact_type
2.0.0;ma_interval
```

Y contienen, entre otros:

```text
precio_energia_indexado_usd_mwh
pci_usd_mwh
mai_usd_mwh
banda_ma
motor_calculo
```

No interpretar `PCi` como precio contractual mensual. El precio mensual es `precio_energia_indexado_usd_mwh`.

---

## 8. Ejecución DVC quinceminutal

### 8.1 Extraer retiros 15min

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

La extracción conserva campos fuente. La conversión a calendario operacional ocurre después, en la etapa de retiros asignados.

---

### 8.2 Calcular factores de asignación DX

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

### 8.3 Construir retiros asignados 15min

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

Estas salidas deben contener:

```text
fecha_operacional
hora_operacional
hora_mes_operacional
cuarto_hora
intervalo_operacional
```

---

### 8.4 Normalizar FR semestrales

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

### 8.5 Extraer pérdidas mensuales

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

### 8.6 Construir energía en punto de compra 15min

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

### 8.7 Generar reporte DVC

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

### 8.8 Validar los contratos de artefactos

Las fronteras productivas utilizan los siguientes schemas:

```text
ma_interval@2.0.0
assigned_withdrawal_interval@2.0.0
purchase_point_energy_interval@2.0.0
dvc_interval@2.0.0
dvc_hour@2.0.0
```

Verifica sincronización de los JSON Schema:

```bat
python tools\schemas\generate_artifact_schemas.py --check
```

Los CSV canónicos deben comenzar con:

```text
schema_version;artifact_type
```

Control rápido de encabezados para un período:

```bat
python -c "import csv; from pathlib import Path; files=[Path(r'data\processed602\ma\mai_15min\mai_15min__z2__202602.csv'),Path(r'data\processed602\dvc
etiros_asignados_15min
etiros_asignados_15min__z2__202602.csv'),Path(r'data\processed602\dvc\pto_compra_15min\energia_pto_compra_15min__z2__202602.csv'),Path(r'reports\dvc602\dvc_15min__202602.csv'),Path(r'reports\dvc602\dvc_horario__202602.csv')]; [(lambda r,p: print(p.name,r.fieldnames[:2]))(csv.DictReader(open(p,encoding='utf-8-sig',newline=''),delimiter=';'),p) for p in files]"
```

La descripción completa está en:

```text
docs/ESQUEMAS_ARTEFACTOS.md
```

---

## 9. Validación de horas esperadas

Comando general:

```bat
python -c "import csv,json; exp={'202601':744,'202602':672,'202603':744,'202604':721,'202605':744,'202609':719}; [print(m,len(list(csv.DictReader(open(fr'reports\dvc\{m}\dvc_horario__{m}.csv',encoding='utf-8-sig',newline=''),delimiter=';'))),'esperado',h) for m,h in exp.items() if __import__('pathlib').Path(fr'reports\dvc\{m}\dvc_horario__{m}.csv').exists()]"
```

---

## 10. Checklist especial abril

Para abril 2026:

```text
Periodo: 2026-04
Horas esperadas: 721
Intervalos esperados por zona: 2884
Día especial: 2026-04-04
Hora especial: hora_operacional 25
```

Validar DVC horario:

```bat
python -c "import csv; p=r'reports\dvc\202604\dvc_horario__202604.csv'; f=open(p,encoding='utf-8-sig',newline=''); r=csv.DictReader(f,delimiter=';'); rows=list(r); print('filas',len(rows)); print([x for x in rows if x.get('fecha_operacional')=='2026-04-04' and x.get('hora_operacional')=='25'][:1])"
```

Esperado:

```text
filas 721
```

---

## 11. Checklist especial septiembre

Para septiembre 2026:

```text
Periodo: 2026-09
Horas esperadas: 719
Intervalos esperados por zona: 2876
Día especial: 2026-09-06
Hora faltante esperada: hora_operacional 1
```

Validar DVC horario:

```bat
python -c "import csv; p=r'reports\dvc\202609\dvc_horario__202609.csv'; f=open(p,encoding='utf-8-sig',newline=''); r=csv.DictReader(f,delimiter=';'); rows=list(r); print('filas',len(rows)); print('hora1_0609',len([x for x in rows if x.get('fecha_operacional')=='2026-09-06' and x.get('hora_operacional')=='1'])); print('hora2_0609',len([x for x in rows if x.get('fecha_operacional')=='2026-09-06' and x.get('hora_operacional')=='2']))"
```

Esperado:

```text
filas 719
hora1_0609 0
hora2_0609 1
```

---

## 12. Comparación metodológica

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
diagnostico_calendario_operacional__202602.csv
```

---

## 12.1 Exportación explícita de compatibilidad

La operación productiva genera únicamente schemas `v2`.

Cuando un consumidor existente requiera el layout histórico:

```bat
ma-dvc export 2026-02 --schema v0.3
```

Salida por defecto:

```text
exports/v0.3/202602/
```

Esta exportación:

- no recalcula MA ni DVC;
- no constituye una segunda metodología;
- parte exclusivamente de artefactos canónicos validados;
- no debe volver a alimentar el flujo productivo;
- no se versiona en Git.

---

## 13. Revisión de manifests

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
granularidad_reporte = 1h_operacional
primary_interval_key = intervalo_operacional
timestamp_is_primary_key = false
schema_dvc_interval = dvc_interval@2.0.0
schema_dvc_hour = dvc_hour@2.0.0
```

Validar que `dvc_horario__YYYYMM.csv` sea consolidación posterior, no cálculo horario directo.

---

## 14. Scripts legacy

Los siguientes scripts se conservan para trazabilidad y comparación:

```text
src/licitacion_2025_02/steps/agregar_cmg_a_horario.py
src/licitacion_2025_02/steps/construir_retiros_asignados_1h.py
src/licitacion_2025_02/steps/construir_energia_punto_compra_1h.py
```

No deben alimentar el flujo productivo mensual `v0.3.0`.

---

## 15. Criterio de aprobación

El reporte mensual puede aprobarse cuando:

1. el MA se ejecutó sin errores;
2. existen `mai_15min__z2` y `mai_15min__z3`;
3. las salidas MAi declaran `ma_interval@2.0.0` e `intervalo_operacional`;
4. los retiros asignados 15min existen para Z2 y Z3 y cumplen `assigned_withdrawal_interval@2.0.0`;
5. la energía punto compra 15min existe para Z2 y Z3 y cumple `purchase_point_energy_interval@2.0.0`;
6. el DVC final generó Excel, CSV 15min, CSV horario, resumen y manifest;
7. `dvc_15min` y `dvc_horario` cumplen `dvc_interval@2.0.0` y `dvc_hour@2.0.0`;
8. `dvc_horario` tiene la cantidad correcta de horas operacionales;
9. el manifest declara metodología, calendario operacional, schemas y política de timestamp;
10. no hay incidencias críticas sin explicación;
11. los archivos de auditoría fueron revisados;
12. el responsable técnico aprueba el resultado.

---

## 16. Comandos completos de corrida mensual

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

## 17. Errores frecuentes

### 17.1 Falta archivo mensual

Revisar:

```text
inputs/monthly/YYYYMM/
data/raw/YYYYMM/
```

### 17.2 Falta modulación para una barra

Revisar la tabla seleccionada por vigencia:

```bat
ma-dvc config check --json
```

Archivos canónicos:

```text
config/references/modulation.toml
inputs/reference/modulation/
```

### 17.3 Barras de retiro sin FR

Revisar:

```text
data/processed/YYYYMM/dvc/pto_compra_15min/energia_pto_compra_15min__YYYYMM__barras_retiro_sin_fr.csv
```

### 17.4 Factor de pérdidas no encontrado

Revisar:

```text
data/staging/YYYYMM/dvc/reference/factores_perdidas__YYYYMM.csv
```

### 17.5 MAi 15min no calza con energía 15min

Revisar que ambos usen:

```text
zona + intervalo_operacional
```

Archivos:

```text
data/processed/YYYYMM/ma/mai_15min/
data/processed/YYYYMM/dvc/pto_compra_15min/
```

### 17.6 Abril queda con 720 horas

Error crítico. Revisar:

```text
config/calendar/exceptions.toml
data/processed/YYYYMM/dvc/retiros_asignados_15min/
reports/dvc/YYYYMM/dvc_horario__YYYYMM.csv
```

El flujo no debe colapsar la hora 25.

### 17.7 Septiembre queda con 720 horas

Error crítico. Revisar que no se haya creado una hora sintética en el día con 23 horas.

---

## 18. Cierre Git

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
git add README.md
git add docs\ARQUITECTURA.md
git add docs\OPERACION_MENSUAL.md
git add docs\POLITICA_DATOS.md
git add docs\NOTA_METODOLOGICA_GRANULARIDAD_15MIN.md
git add docs\COMPARACION_METODOLOGIAS.md
git commit -m "docs: documenta calendario operacional y cambio de hora"
git push
```
