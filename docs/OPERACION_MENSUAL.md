# Operación mensual

## Licitación de Suministro 2025/02 — MA y DVC

La operación productiva utiliza corridas inmutables. Cada intento crea un `run_id`, inmoviliza sus
insumos, ejecuta el workflow dentro de una carpeta propia y sella un manifest verificable. Ninguna
corrida anterior se sobrescribe.

## 1. Preparación

Desde CMD de Windows:

```bat
cd /d "C:\Trabajo\licitacion-2025-02-ma-dvc"
call ".venv\Scripts\activate.bat"

git status
ma-dvc version
ma-dvc config check --contract licitacion_2025_02
```

Para una corrida publicable, Git debe estar disponible y el working tree debe estar limpio.

## 2. Insumos del período

Para `2026-06`, entre otros:

```text
data/raw/202606/cmg/cmg2606_15min_formateado.csv

data/raw/202606/balance/
├── Medidas_Valorizadas_15min_Norte Distribución.csv
└── Medidas_Valorizadas_15min_Sur Distribución.csv

inputs/monthly/202606/dvc/asignacion_dx/Asignacion DX 2606Def.csv
```

Las referencias anuales, semestrales, maestras y contractuales se resuelven desde el perfil TOML.
La modulación se selecciona por vigencia, no mediante una copia mensual.

## 3. Diagnóstico previo

```bat
ma-dvc doctor 2026-06 --contract licitacion_2025_02
```

`doctor` comprueba:

```text
Python 3.12;
identidad y limpieza Git;
insumos requeridos;
espacio libre conservador;
capacidad de hardlink;
longitud estimada de rutas Windows;
permisos de escritura;
presupuesto de rendimiento.
```

Un `WARNING` debe revisarse. Un `FAIL` impide iniciar una corrida productiva.

## 4. Plan

```bat
ma-dvc plan 2026-06 --contract licitacion_2025_02
```

El grafo comprende:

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

El plan de Fase 8 continúa siendo útil para revisar dependencias. La corrida inmutable ejecuta el
mismo grafo, pero reescribe todas las rutas hacia su workspace aislado.

## 5. Corrida completa

```bat
ma-dvc run 2026-06 --contract licitacion_2025_02
```

La salida informa el `run_id`, la carpeta, el estado y si la corrida quedó publicable. La estructura
principal es:

```text
runs/licitacion_2025_02/202606/<run_id>/
├── inputs/
├── intermediate/
├── outputs/
├── logs/
├── validation/
├── internal/
├── run_manifest.json
└── run_manifest.sha256
```

Una corrida completa y aprobada queda `VALIDATED`. Una corrida correcta pero no publicable queda
`COMPLETED`; por ejemplo, si se permitió código dirty, se usaron referencias externas o fue parcial.
Una falla queda sellada como `FAILED` con sus errores y evidencias disponibles.

## 6. Políticas de snapshot

Modo productivo predeterminado:

```bat
ma-dvc run 2026-06 --snapshot-mode content_store
```

Los archivos se almacenan una vez por SHA-256 bajo `runs/_objects/sha256/` y se materializan en la
corrida mediante hardlink o copia verificada.

Modo excepcional:

```bat
ma-dvc run 2026-06 --snapshot-mode reference
```

No copia insumos pesados y conserva rutas externas; por diseño, esa corrida no puede publicarse.

## 7. Reanudación y ejecución parcial

Una reanudación siempre crea una corrida nueva:

```bat
ma-dvc run 2026-06 --resume
```

El sistema selecciona la última corrida del mismo contrato/período, verifica su manifest y continúa
desde la etapa fallida. También puede indicarse el padre:

```bat
ma-dvc run 2026-06 --parent-run <run_id> --from perdidas
```

Se rechaza la reutilización si cambió alguno de estos elementos:

```text
contrato o período;
commit Git;
configuración fuente;
hashes de insumos y plantilla;
contrato de salidas de una etapa.
```

`--resume` y `--force` son excluyentes. Una ejecución parcial sin lineage es rechazada.

## 8. Modo transitorio in-place

```bat
ma-dvc run 2026-06 --in-place
```

Este modo conserva el comportamiento de Fase 8 y escribe en `data/` y `reports/`. Se admite solo
para diagnóstico o transición; no genera una corrida publicable.

## 9. Inspección y verificación

```bat
ma-dvc runs list 2026-06
ma-dvc runs show 2026-06 --run <run_id>
ma-dvc verify "runs\licitacion_2025_02\202606\<run_id>"
```

`verify` recalcula hashes y tamaños, revisa el sidecar del manifest, rutas seguras y archivos
inesperados. También admite un ZIP autocontenido:

```bat
ma-dvc verify "C:\ruta\paquete_corrida.zip"
```

## 10. Rendimiento

La corrida registra:

```text
velocidad de retiros asignados;
velocidad de energía punto compra Z2/Z3;
duración DVC;
duración completa del workflow;
tiempos de snapshot, workflow y sellado;
motor y parámetros de validación de las rutas rápidas.
```

`config/performance/budgets.toml` contiene umbrales mínimos de publicación. Una corrida que no los
aprueba puede conservarse para diagnóstico, pero no queda `VALIDATED` ni puede publicarse.

La comparación formal v0.3/v0.4 utiliza la misma máquina, los mismos insumos, tres repeticiones
frías y tres calientes. Se exige razón de duración `v0.4 / v0.3 <= 1,0` tanto para el workflow
central como para la duración total con reproducibilidad.

## 11. Publicación

Solo después de verificación:

```bat
ma-dvc publish 2026-06 --run <run_id>
```

La publicación exige:

```text
status = VALIDATED;
corrida completa;
manifest sellado;
Git limpio e identificado;
snapshot content_store;
controles aprobados;
presupuesto de rendimiento aprobado;
verificación integral PASS.
```

La corrida original no cambia. Se crea:

```text
runs/_published/licitacion_2025_02/202606/<run_id>/
├── publication_manifest.json
├── run_manifest.json
└── artefactos de la corrida
```

`current.json` identifica la publicación vigente y puede apuntar a una nueva publicación posterior;
los directorios publicados permanecen inmutables.

## 11.1 Paquete oficial mensual

El paquete externo se construye solamente desde la publicación vigente, nunca desde `reports/`
mutable ni desde una corrida no publicada:

```bat
ma-dvc package 2026-06 --contract licitacion_2025_02 --run <run_id>
```

La salida única queda en `packages/official/<contract_id>/<YYYYMM>/` e incluye un ZIP y su sidecar
SHA-256. El paquete contiene informe, datos canónicos, parámetros, controles, manifests,
configuración, schemas, software y SBOM; excluye insumos brutos y material local. Verifique antes
de distribuir:

```bat
ma-dvc verify "packages\official\licitacion_2025_02\202606\<paquete>.zip"
certutil -hashfile "packages\official\licitacion_2025_02\202606\<paquete>.zip" SHA256
```

El comando no sobrescribe un paquete existente y exige Git limpio, publicación `current` y
verificación integral de la fuente. La política de empaquetado y los JSON Schema se leen del
snapshot de código/configuración de la misma corrida publicada; por ello, una publicación creada
antes de incorporar esta capacidad debe regenerarse y publicarse nuevamente antes de empaquetar.

## 11.2 Validación formal de la corrida

Antes de publicar, inspeccione los tres informes generados dentro de la corrida:

```bat
ma-dvc validate run 2026-06 --run <run_id>
dir "runs\licitacion_2025_02\202606\<run_id>\validation"
```

Deben existir `validation_report.json`, `validation_report.csv` y `validation_report.xlsx`. Para la
operación oficial el resultado requerido es `PASS`, el performance gate debe ser `PASS` y la
verificación post-sellado debe aprobar. Un `FAIL` bloquea `VALIDATED` y `PUBLISHED`.

## 12. Exportación de compatibilidad

Después de una corrida v2 validada, la exportación de layout anterior se ejecuta por `run_id`:

```bat
ma-dvc export 2026-06 --schema v0.3 --run <run_id>
ma-dvc verify "exports\v0.3\licitacion_2025_02\202606\<run_id>"
```

No recalcula MA ni DVC, genera ocho artefactos y un manifest verificable. No vuelva a ejecutar el
exportador para el mismo `run_id`: la carpeta es inmutable. `--in-place` existe solo para transición
y no se utiliza en publicación oficial.

## 13. Cierre operativo

```bat
git status
```

La operación no debe modificar archivos versionados. `runs/`, `data/`, `reports/`, `_runs/` y
`exports/` están fuera de Git.
