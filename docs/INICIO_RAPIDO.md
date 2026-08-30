# Inicio rápido para operadores

Esta guía explica las dos interfaces soportadas de `MA/DVC v0.5.0`: la aplicación Windows portable y la CLI `ma-dvc`. Ambas consumen la misma `AppFacade`, escriben corridas inmutables en el mismo workspace y producen los mismos resultados económicos.

## 1. Carpetas que usa el producto

| Concepto | Portable Windows | CLI desde repositorio o wheel |
|---|---|---|
| Producto | carpeta descomprimida que contiene `MA-DVC.exe` | instalación Python administrada con `uv` o wheel |
| Raíz operacional | `%LOCALAPPDATA%\CoordinadorElectrico\ma-dvc\runtime\0.5.0` | raíz indicada con `--root` |
| Corridas | `%LOCALAPPDATA%\CoordinadorElectrico\ma-dvc\runs` | `%LOCALAPPDATA%\CoordinadorElectrico\ma-dvc\runs` por defecto |
| Packages | `%LOCALAPPDATA%\CoordinadorElectrico\ma-dvc\packages\official` | misma convención o `--output-dir` |
| Logs y exportaciones | workspace externo | workspace externo |

La carpeta portable se conserva intacta. Al primer inicio se materializa una raíz operacional escribible bajo el workspace del usuario; allí se incorporan los inputs mensuales y semestrales.

## 2. Primera ejecución con la GUI portable

1. Descomprima `MA-DVC-0.5.0-windows-x64.zip` en una carpeta de usuario.
2. Ejecute `MA-DVC.exe` con doble clic.
3. Abra **Insumos**.
4. Escriba el período, por ejemplo `2026-07`, y pulse **Actualizar inventario**.
5. Para cada fila en estado `FALTA`, pulse **Seleccionar archivo** y elija el archivo oficial correspondiente.
6. Cuando el inventario indique `LISTO`, pulse **Continuar a preflight**.
7. En **Ejecutar**, pulse **Ejecutar preflight**. No inicie el cálculo mientras existan errores.
8. Pulse **Ejecutar período** y siga las etapas en **Progreso**. Para una corrida nueva sin caché, active **Recalcular desde cero**. En rangos interrumpidos, active **Reanudar rango** para conservar meses completos.
9. Revise la nueva corrida en **Corridas** y sus resultados en **Resultados**.
10. Use **Publicar** para finalizar, publicar y generar el package solo después de la revisión técnica.

La GUI nunca reemplaza silenciosamente un input distinto. Un reemplazo requiere confirmación y conserva el nuevo SHA-256.

## 3. Primera ejecución con CLI

Desde CMD:

```bat
cd /d C:\Trabajo\licitacion-2025-02-ma-dvc
set "ROOT=C:\Trabajo\licitacion-2025-02-ma-dvc"
set "CONTRACT=licitacion_2025_02"
set "PERIOD=2026-07"
```

Para operar sobre los mismos archivos incorporados por la GUI portable, use en cambio:

```bat
set "ROOT=%LOCALAPPDATA%\CoordinadorElectrico\ma-dvc\runtime\0.5.0"
```

Sincronice el rango completo si ya dispone de una raíz canónica con el mismo layout:

```bat
uv run --locked ma-dvc inputs sync "C:\Ruta\fuentes-oficiales" 2026-01 2026-07 --root "%ROOT%" --contract %CONTRACT%
```

Inventario:

```bat
uv run --locked ma-dvc inputs list %PERIOD% --root "%ROOT%" --contract %CONTRACT%
```

Si no dispone del layout completo, importe cada archivo faltante usando la clave mostrada por el inventario:

```bat
uv run --locked ma-dvc inputs import %PERIOD% --root "%ROOT%" --contract %CONTRACT% --key cmg_15min --source "C:\Ruta\cmg2607_15min_formateado.csv"
```

Repita para `balance_norte`, `balance_sur`, `asignacion_dx` y, en julio–diciembre, `fr_semester`, `withdrawal_dictionary` y `purchase_points`.

Preflight y ejecución:

```bat
uv run --locked ma-dvc plan %PERIOD% --root "%ROOT%" --contract %CONTRACT%
uv run --locked ma-dvc run %PERIOD% --root "%ROOT%" --contract %CONTRACT%
```

## 4. Recalcular sin destruir el histórico

`--force` crea una corrida nueva; no sobrescribe la anterior:

```bat
uv run --locked ma-dvc run 2026-07 --root "%ROOT%" --contract %CONTRACT% --force
uv run --locked ma-dvc runs list 2026-07 --root "%ROOT%" --contract %CONTRACT%
```

Seleccione cuál será la corrida operacional `current`:

```bat
uv run --locked ma-dvc runs use 2026-07 --root "%ROOT%" --contract %CONTRACT% --run <run_id>
```

## 5. Ejecutar y reanudar un rango

```bat
uv run --locked ma-dvc run-range 2026-01 2026-07 --root "%ROOT%" --contract %CONTRACT%
```

Si se interrumpe, use el `batch_id` mostrado por el comando:

```bat
uv run --locked ma-dvc run-range 2026-01 2026-07 --root "%ROOT%" --contract %CONTRACT% --resume --batch <batch_id>
```

Los meses ya completados no se repiten.

## 6. Historial y resultados

```bat
uv run --locked ma-dvc runs list 2026-07 --root "%ROOT%" --contract %CONTRACT%
uv run --locked ma-dvc runs show 2026-07 --root "%ROOT%" --contract %CONTRACT% --run current
uv run --locked ma-dvc runs open 2026-07 --root "%ROOT%" --contract %CONTRACT% --run current --artifact technical
```

Los aliases son:

- `latest`: última corrida técnica sellada;
- `current`: corrida elegida para operación;
- `published`: publicación oficial vigente.

El histórico incluye DVC total, estado económico, performance, publicación, package, versión, commit y rutas de evidencia.

## 7. Finalizar y verificar

```bat
uv run --locked ma-dvc finalize run 2026-07 --root "%ROOT%" --contract %CONTRACT% --run current
uv run --locked ma-dvc runs show 2026-07 --root "%ROOT%" --contract %CONTRACT% --run current
uv run --locked ma-dvc runs open 2026-07 --root "%ROOT%" --contract %CONTRACT% --run published --artifact package
```

Finalizar es idempotente: repetir el comando no recalcula MA/DVC ni modifica la corrida sellada.

## 8. Diagnóstico rápido

GUI: abra **Diagnóstico**.

CLI:

```bat
uv run --locked ma-dvc doctor 2026-07 --root "%ROOT%" --contract %CONTRACT%
uv run --locked ma-dvc config check --root "%ROOT%" --contract %CONTRACT%
uv run --locked ma-dvc workspace show --prepare
```

No continúe si el preflight o el diagnóstico terminan en `FAIL`.
