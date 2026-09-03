# UAT y release de `v0.5.0`

## 1. Regla de salida

`v0.5.0` solo se publica si la candidata funcional probada conserva el mismo código productivo que la versión final, la GUI y la CLI operan sobre el mismo núcleo, el baseline 2026S1 no cambia y tanto la candidata como el artefacto exacto del tag superan verificación, Microsoft Defender y smoke sin entorno de desarrollo. Authenticode se verifica cuando existen credenciales institucionales de firma.

La evidencia operacional completa permanece fuera de Git. El repositorio conserva solo la captura canónica y `docs/assets/UAT-v0.5.0-sanitizado.json`; el mismo JSON sanitizado se adjunta a la GitHub Release.

## 2. Matriz mínima

| Área | Aceptación |
|---|---|
| Baseline 2026S1 | enero–junio sin deriva contra golden y baseline liberado |
| Julio 2026 | input inventory, preflight, corrida GUI, corrida CLI forzada y comparación |
| MA | Z2/Z3 y gráficos presentes en Excel oficial |
| DVC | total mensual y desglose CNE conciliados |
| Historial | dos corridas de julio visibles, con `run_id` y manifests distintos |
| Rango | secuencial, checkpoint y reanudación sin repetir meses completos |
| Lifecycle | económica, performance, elegibilidad, publicación y package separados |
| Windows | EXE portable, sin admin/Python/Git/uv/PowerShell externo |
| Encoding | rutas, nombres y mensajes con espacios y acentos |
| Autoría | todos los commits desde `v0.4.10` autorizados |
| Release | wheel, sdist, ZIP portable, SBOM, provenance y checksums |

## 3. Evidencia local

```text
C:\Trabajo\_uat-v050\
├── evidence\gui-final\
├── evidence\gui-live-run\
├── evidence\gui-live-observation\
├── evidence\cli\
├── evidence\range\
├── release-evidence\
└── workspace-range\
```

No copie raw inputs ni runs completos al repositorio.

## 4. UAT GUI portable de julio

1. Descargue el artifact Windows del SHA candidato.
2. Consúmalo y verifíquelo con `tools.build.consume_ci_artifact`.
3. Abra `MA-DVC.exe` una vez para materializar la raíz operacional escribible.
4. Desde CMD sincronice enero–julio desde la raíz canónica de fuentes con `ma-dvc inputs sync`; en **Insumos**, seleccione `2026-07` y confirme los siete requisitos declarados.
5. Confirme que el inventario indica `LISTO` y muestra SHA-256.
6. Ejecute preflight y corrija cualquier bloqueo.
7. Ejecute julio y espere el término de todas las etapas. Mantenga **Recalcular desde cero** desactivado en la primera corrida.
8. Revise historial, resultados, DVC CNE, MA Z2/Z3 y Excel. Verifique también que **Recalcular desde cero** y **Reanudar rango** estén visibles y explicados.
9. Finalice la corrida y verifique publicación y package.
10. Capture el dashboard real para `docs/assets/gui-dashboard-v0.5.0.png`.

## 5. UAT CLI de julio

La CLI usa la misma raíz operacional y el mismo workspace. Primero identifique esas rutas en **Diagnóstico** o con `workspace show`.

```bat
ma-dvc inputs sync "<raíz-fuente>" 2026-01 2026-07 --root "<raíz-operacional>" --contract licitacion_2025_02
ma-dvc inputs list 2026-07 --root "<raíz-operacional>" --contract licitacion_2025_02
ma-dvc plan 2026-07 --root "<raíz-operacional>" --contract licitacion_2025_02
ma-dvc runs list 2026-07 --root "<raíz-operacional>" --contract licitacion_2025_02
```

Cree una segunda corrida inmutable:

```bat
ma-dvc run 2026-07 --root "<raíz-operacional>" --contract licitacion_2025_02 --force
```

Compare ambas corridas con `tools.uat.v050 compare`. Se exige DVC total dentro de `0.01 US$`, `run_id` distintos y manifests distintos.

## 6. Histórico y rango

```bat
ma-dvc runs list --from 2026-01 --to 2026-07 --root "<raíz-operacional>" --contract licitacion_2025_02
ma-dvc run-range 2026-01 2026-07 --root "<raíz-operacional>" --contract licitacion_2025_02
```

La UAT ejecuta enero–julio en un workspace aislado y reanuda el mismo batch `COMPLETED`; el catálogo anterior y posterior debe conservar exactamente los siete `run_id`. Los fallos intermedios se cubren además con fixtures controlados.

## 7. Branches y release

```text
features cerradas → PR a dev
→ dev integrado
→ release/v0.5.0
→ UAT y promoción final
→ PR release/v0.5.0 a main
→ merge commit en main
→ tag anotado v0.5.0
→ artifacts exactos del tag
→ GitHub Release
→ fast-forward dev a main
→ eliminación de release/v0.5.0
```

Los PR usan merge commit para preservar commits significativos y un punto explícito de integración.

Audite la autoría acumulada antes del PR final:

```bat
uv run --locked python -m tools.git.check_authorship audit-range --base v0.4.10 --head HEAD --mode release --report _ci/authorship-release.json
```

## 8. Firma y antivirus

La distribución de release exige Microsoft Defender en `PASS`, checksum externo, SBOM, provenance y smoke autocontenido.

La firma Authenticode es una capacidad soportada, no un prerrequisito de `v0.5.0`. Si existen `WINDOWS_SIGNING_PFX_BASE64` y `WINDOWS_SIGNING_PFX_PASSWORD`, el pipeline firma el ejecutable y verifica la firma. Si no existen credenciales institucionales, `SIGNING.json` registra `NOT_CONFIGURED` y la release puede continuar siempre que el resto de los gates obligatorios permanezca en `PASS`.

No se generan certificados autofirmados para aparentar una identidad institucional.

## 9. Assets de GitHub Release

```text
MA-DVC-0.5.0-windows-x64.zip
MA-DVC-0.5.0-windows-x64.zip.sha256.txt
licitacion_2025_02_ma_dvc-0.5.0-py3-none-any.whl
licitacion_2025_02_ma_dvc-0.5.0.tar.gz
SBOM.spdx.json
CHECKSUMS.sha256
UAT-v0.5.0-sanitizado.json
RELEASE-MANIFEST.json
```

Cree primero una release **draft**, adjunte todos los assets, verifique checksums y luego publíquela.

## 10. Cierre

La release queda cerrada cuando:

1. UAT GUI y CLI de julio está en PASS;
2. baseline 2026S1 sigue en PASS;
3. DVC CNE, MA y Excel están aceptados;
4. distribución, Microsoft Defender y smoke están en PASS; Authenticode se verifica cuando está configurado;
5. CI de release, `dev` y `main` está verde;
6. tag `v0.5.0` apunta al merge de `main`;
7. GitHub Release contiene todos los assets y checksums;
8. `dev`, `main` y el commit del tag están alineados;
9. ramas feature y release fueron eliminadas;
10. autoría acumulada desde `v0.4.10` está en PASS.

## Aceptación de experiencia operacional

Antes de promover una versión candidata se comprueba en la aplicación Windows:

1. preflight visible con distinción entre `PASS`, `WARNING` y `FAIL`;
2. etapas incrementales, incluida la modulación contractual;
3. log resumido en tiempo real y log técnico persistente;
4. `FAILED` cuando el núcleo falla, sin falsos `COMPLETED`;
5. historial y resultados actualizados automáticamente;
6. apertura real del reporte técnico, informe oficial y package;
7. acciones oficiales deshabilitadas hasta completar el lifecycle;
8. tema claro y oscuro legibles;
9. versión, commit, rama y workspace visibles;
10. workspace corto y presupuesto real de rutas Windows.

La evidencia de una corrida publicada debe registrar cálculo `COMPLETED`,
validación económica `PASS`, performance `PASS`, elegibilidad `ELIGIBLE`,
publicación activa y package `VERIFIED`.
