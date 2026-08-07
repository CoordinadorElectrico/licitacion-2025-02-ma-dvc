# Operación mensual

## Licitación de Suministro 2025/02 — MA y DVC

Esta guía describe la operación mensual mediante el orquestador de `v0.4.0`. El operador prepara los insumos, revisa el plan y ejecuta el período con un comando principal.

## 1. Preparación

Desde CMD de Windows:

```bat
cd /d "C:\Trabajo\licitacion-2025-02-ma-dvc"
call ".venv\Scripts\activate.bat"

git status
ma-dvc version
ma-dvc config check
```

La corrida productiva debe comenzar desde un commit identificado y un working tree limpio.

## 2. Período

Formato recomendado:

```text
YYYY-MM
```

Ejemplo:

```text
2026-06
```

Las carpetas de proceso utilizan `YYYYMM` y algunos archivos MA conservan `YYMM` por continuidad de nombre.

## 3. Insumos mínimos

Para `2026-06`:

```text
data/raw/202606/cmg/cmg2606_15min_formateado.csv

data/raw/202606/balance/
├── Medidas_Valorizadas_15min_Norte Distribución.csv
└── Medidas_Valorizadas_15min_Sur Distribución.csv

inputs/monthly/202606/dvc/asignacion_dx/Asignacion DX 2606Def.csv
```

Referencias controladas:

```text
config/contracts/licitacion_2025_02.toml
config/calendar/exceptions.toml
config/references/cpi.toml
config/references/modulation.toml
inputs/reference/cpi/cpi_cne.csv
inputs/reference/modulation/
inputs/annual/2026/dvc/
inputs/semester/2026S1/dvc/
inputs/master/dvc/
```

La modulación se selecciona por vigencia; no se copia mensualmente.

## 4. Plan previo y selector contractual

Listar los perfiles instalados:

```bat
ma-dvc contracts list
```

Examinar el perfil productivo:

```bat
ma-dvc contracts show licitacion_2025_02
```

Validar configuración y referencias:

```bat
ma-dvc config check --contract licitacion_2025_02
```

Construir el plan sin ejecutar:

```bat
ma-dvc plan 2026-06 --contract licitacion_2025_02
```

El plan informa el estado de cada etapa:

```text
READY    lista para ejecutar
CACHED   salidas e insumos coinciden con una firma válida
STALE    existen salidas, pero su firma no es válida
BLOCKED  faltan insumos o dependencias
```

La salida JSON es útil para automatización y auditoría:

```bat
ma-dvc plan 2026-06 --json > "_runs\plan_202606.json"
```

## 5. Ejecución mensual

Corrida completa:

```bat
ma-dvc run 2026-06 --contract licitacion_2025_02
```

La ejecución recorre:

```text
preflight
→ MA
→ retiros
→ asignación DX
→ retiros asignados
→ FR
→ pérdidas
→ energía punto compra
→ DVC
→ controles
→ reportes
```

El CLI muestra el inicio de cada etapa, transmite los logs de los procesos hijos y presenta al final duración, estado y salidas por etapa.

## 6. Reanudación y ejecución parcial

Validar sin ejecutar comandos:

```bat
ma-dvc run 2026-06 --dry-run
```

Reanudar una corrida usando hashes de insumos, comandos y salidas:

```bat
ma-dvc run 2026-06 --resume
```

Recalcular aunque existan resultados previos:

```bat
ma-dvc run 2026-06 --force
```

Ejecutar un rango inclusivo de etapas:

```bat
ma-dvc run 2026-06 --from perdidas --to reportes
```

Las etapas disponibles son:

```text
ma
retiros
asignacion_dx
retiros_asignados
fr
perdidas
energia_punto_compra
dvc
controles
reportes
```

`--resume` y `--force` son excluyentes. Sin ninguna de esas opciones, el orquestador rechaza una ejecución que pudiera sobrescribir salidas existentes.

Códigos de salida:

```text
0    ejecución correcta
2    preflight no aprobado
3    error de ejecución
4    conflicto con salidas existentes
5    controles mensuales no aprobados
130  interrupción solicitada por el operador
```

## 7. Salidas principales

```text
data/processed/202606/dvc/retiros/
data/processed/202606/dvc/asignacion/
data/processed/202606/dvc/retiros_asignados_15min/
data/staging/202606/dvc/reference/
data/processed/202606/dvc/pto_compra_15min/
reports/dvc/202606/
```

Resultados finales:

```text
reports/dvc/202606/DVC_Licitacion2025_02__202606.xlsx
reports/dvc/202606/dvc_15min__202606.csv
reports/dvc/202606/dvc_horario__202606.csv
reports/dvc/202606/dvc_resumen__202606.json
reports/dvc/202606/DVC_Licitacion2025_02__202606__manifest.json
```

## 8. Controles mínimos

Validar:

```text
cantidad de intervalos MA por zona;
cantidad de horas operacionales;
ausencia de duplicados por clave canónica;
barras sin FR;
barras sin modulación;
factores de pérdidas disponibles;
DVC = Eeq × MAi por intervalo;
DVC horario = suma de DVC intervalar;
DVC total = DVC Z2 + DVC Z3.
```

Horas esperadas de referencia:

```text
enero 2026       744
febrero 2026     672
marzo 2026       744
abril 2026       721
mayo 2026        744
junio 2026       720
septiembre 2026  719
```

## 9. Paridad del motor DVC

La refactorización se verifica sin modificar resultados oficiales:

```bat
python tools\validation\validate_dvc_parity_2026s1.py --period 2026-06 --output-dir "_runs\fase7_paridad_dvc"
```

El resultado debe ser `PASS`. Esta herramienta compara el motor modular contra resultados previamente aprobados; no forma parte de la liquidación mensual.

## 10. Exportación de layout v0.3

La salida productiva principal es schema v2. La exportación se utiliza solo cuando un consumidor necesita el layout anterior:

```bat
ma-dvc export 2026-06 --schema v0.3
```

Debe ejecutarse únicamente después de una corrida completa cuyos artefactos fuente sean v2. No recalcula MA ni DVC.

## 11. Excel

La plantilla MA conserva:

```text
diseño institucional;
hojas de presentación;
gréticos y formato;
control opcional de paridad.
```

No conserva la autoridad sobre:

```text
CPI productivo;
parámetros contractuales;
PrecioEnergía;
PCi;
MAi;
DVC.
```

La fuente de verdad es la configuración tipada y el motor Python.

## 12. Aprobación técnica

Un período es aprobable cuando:

```text
la ejecución termina sin errores críticos;
los schemas son válidos;
los manifests corresponden al período;
los controles de calendario pasan;
las conciliaciones económicas pasan;
los archivos Excel y CSV finales existen;
las incidencias están explicadas;
el responsable técnico aprueba el resultado.
```

## 13. Git

No se versionan corridas mensuales:

```text
data/raw/
data/staging/
data/processed/
reports/
inputs/monthly/
_runs/
exports/
```

Después de operar:

```bat
git status
```

Una corrida no debe ensuciar el repositorio.
