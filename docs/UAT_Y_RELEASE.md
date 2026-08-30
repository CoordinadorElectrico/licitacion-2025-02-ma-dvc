# UAT y release

## 1. Propósito

Este documento define la aceptación final y la publicación de una release de `licitacion-2025-02-ma-dvc`. La UAT comprueba que el software instalado desde wheel puede operar sin depender del entorno editable del desarrollador y que conserva el baseline económico gobernado.

La release no sustituye las autorizaciones institucionales sobre código, datos, resultados o destinatarios. La distribución se rige por [`NOTICE.md`](../NOTICE.md).

## 2. Alcance mínimo de UAT

La UAT de `v0.4.0` cubre enero–junio de 2026 y verifica conjuntamente:

```text
instalación limpia desde wheel
→ configuración y doctor
→ ejecución inmutable de seis períodos
→ verificación y validación sellada
→ paridad económica contra golden
→ presupuestos de rendimiento
→ publicación y paquete representativo de junio
→ reproducibilidad byte a byte del paquete
```

La comparación autoritativa usa `tests/golden/2026S1/expected_totals.json`. El baseline no se modifica para aprobar la release.

## 3. Criterios económicos

Por cada período se exige:

- horas e intervalos operacionales iguales al golden;
- precio indexado dentro de la tolerancia gobernada;
- energía equivalente Z2, Z3 y total dentro de `1e-6 MWh`;
- DVC Z2, Z3 y total dentro de `0.01 US$`;
- corrida `VALIDATED`, verificación `PASS` y `publishable = true`.

Para el semestre se exige:

```text
horas operacionales       4345
energía equivalente total 669164.779384948349 MWh
DVC total                 -15145795.443761174676 US$
```

La precisión autoritativa permanece en el JSON golden.

## 4. Rendimiento

No se repite el benchmark formal cold/warm de la release anterior durante cada UAT. La aceptación combina:

1. evidencia formal preservada de la comparación `v0.3.1 → v0.4.0`;
2. presupuesto absoluto de publicación en `config/performance/budgets.toml`;
3. duración y métricas registradas por las seis corridas UAT;
4. ausencia de regresiones en los benchmarks sintéticos de CI.

Cada corrida debe respetar, como mínimo:

```text
workflow completo <= 1200 s
etapa DVC          <= 300 s
```

## 5. Entorno limpio

La UAT primaria se ejecuta con:

- Python 3.12;
- wheel construido desde el commit candidato;
- entorno virtual nuevo;
- `PYTHONPATH` vacío;
- inputs oficiales locales verificados por hash;
- raíz de corridas separada de la operación mensual;
- Git del repositorio fuente limpio.

El código instalado se consulta mediante:

```bat
ma-dvc version --json
```

La ruta del ejecutable debe pertenecer al entorno UAT, no a `.venv` del repositorio.

## 6. Segunda persona

Una persona autorizada y ajena al desarrollo ejecuta, como mínimo, junio de 2026 desde el wheel y siguiendo [`GUIA_OPERADOR.md`](GUIA_OPERADOR.md). Debe producir y verificar:

- `doctor` y `plan` en PASS;
- corrida inmutable nueva;
- `verify` y `validate run` en PASS;
- DVC dentro del golden;
- publicación UAT;
- paquete oficial verificable y reproducible.

La evidencia debe registrar nombre, rol, fecha, commit, versión instalada, `run_id`, SHA-256 del paquete y resultado final. La firma o aprobación ocurre fuera de Git.

## 7. Deriva de referencias

Antes del tag se revisa `tests/golden/2026S1/reference_state_drift.json`. Para cada registro `content_drift_requires_governance_review` debe existir evidencia externa de una decisión:

- restaurar la referencia autoritativa del baseline; o
- aprobar la referencia vigente, documentar su procedencia y demostrar el impacto económico.

La UAT económica por sí sola no reemplaza la aprobación de procedencia.

## 8. Gate institucional

Antes de etiquetar `v0.4.0` debe constar aprobación sobre:

- modalidad jurídica y alcance de uso;
- titularidad y aviso de copyright;
- destinatarios autorizados;
- clasificación de inputs y resultados;
- canal de soporte;
- canal de vulnerabilidades;
- garantías y responsabilidad;
- política de retención;
- deriva de referencias 2026S1.

Mientras un gate permanezca pendiente no se distribuye el código a la industria. Puede mantenerse un candidato interno sin tag público.

## 9. Flujo de ramas

```text
release/* desde dev
→ UAT y gates institucionales
→ versión 0.4.0 y CHANGELOG
→ PR release/* → dev (merge commit)
→ CI de dev
→ PR dev → main (merge commit)
→ CI de main
→ tag anotado local
→ corrida final representativa desde el tag
→ paquete y activos de release
→ push del tag
→ GitHub Release
→ fast-forward de dev a main
```

El PR `dev → main` usa merge commit para conservar a `dev` como ancestro y permitir su sincronización posterior por fast-forward.

## 10. Activos de release

La entrega controlada incluye:

```text
source archive exacto del tag
wheel 0.4.0
uv.lock
requirements.txt
NOTICE.md
SECURITY.md
SBOM SPDX
informe UAT sanitizado
manifest de release
CHECKSUMS.sha256
paquete oficial de junio + sidecar
```

Los activos no incluyen raw, inputs mensuales, runs completos, logs personales, `.git`, `.venv`, caches ni evidencia interna no autorizada.

## 11. Corrida final desde el tag

Antes de publicar la release se crea un worktree del tag local `v0.4.0`, se instalan sus dependencias desde lockfile y se ejecuta junio de 2026 con inputs autorizados enlazados al worktree.

La corrida final debe:

- declarar versión `0.4.0`;
- registrar el commit exacto del tag;
- reproducir el golden de junio;
- superar `verify` y `validate run`;
- publicarse en una raíz de release separada;
- generar dos paquetes con el mismo SHA-256.

Solo después se empuja el tag al remoto.

## 12. GitHub Release

La release se crea sobre el tag `v0.4.0` con:

- título claro;
- notas de alcance, metodología, UAT, compatibilidad y seguridad;
- assets y checksums;
- aviso de distribución controlada;
- ausencia de afirmaciones regulatorias o de licencia no aprobadas.

La release no se marca como pre-release una vez aprobada. El repositorio permanece privado o con acceso controlado mientras lo exija `NOTICE.md`.

## 13. Evidencia y retención

Conservar fuera de Git:

- reportes UAT primario y de segunda persona;
- aprobación institucional;
- revisión de deriva;
- logs sanitizados;
- manifests de las corridas;
- paquete final y sidecar;
- bundle de release y checksum;
- captura o enlace del CI de `dev` y `main`;
- identidad del tag y de la GitHub Release.

## 14. Criterio de cierre

La release está cerrada cuando:

1. UAT enero–junio está en PASS;
2. segunda persona está en PASS;
3. deriva y gates institucionales están aprobados;
4. versión y changelog son definitivos;
5. CI de `dev` y `main` está verde;
6. tag anotado corresponde a `main`;
7. corrida final desde tag conserva el golden;
8. paquete final es verificable y reproducible;
9. assets y checksums están publicados;
10. `dev` vuelve a quedar alineado con `main`;
11. la auditoría de autoría desde el tag anterior está en PASS.

## 15. Baseline auténtico de la release v0.4.0

La evolución posterior utiliza una segunda referencia que no reemplaza el golden histórico. Su objetivo es congelar exactamente lo que fue calculado, validado, publicado y empaquetado por `v0.4.0`.

La selección canónica está en:

```text
tests/golden/2026S1/released_v0.4.0.selection.json
```

Cada `run_id` debe verificarse de manera explícita. No se admite sustituirlo por la corrida más reciente ni por un alias mutable.

La captura se ejecuta con:

```bat
uv run --locked python -m tools.baseline.capture_released_v040 capture
uv run --locked python -m tools.baseline.capture_released_v040 check
```

La herramienta exige para los seis períodos:

- corrida `VALIDATED`, completa, sellada, publicable y asociada al commit de `v0.4.0`;
- `validation_report.json` pre-sellado en `PASS` y `PENDING`, más validación sellada `PASS` y publicable;
- publicación inmutable coherente con el manifest de corrida;
- package oficial y sidecar íntegros;
- igualdad entre DVC quinceminutal, DVC horario y resumen mensual dentro de tolerancias;
- paridad con el golden histórico;
- coincidencia de referencias versionadas y snapshots de las seis corridas.

El resultado versionado es `tests/golden/2026S1/released_v0.4.0.json`. La CI valida su consistencia interna; la comprobación completa contra runs y packages se ejecuta en el entorno operacional que conserva esa evidencia.

## 16. Checksum de handoffs

El checksum de un ZIP de traspaso se calcula después de cerrar el ZIP y se guarda como archivo hermano externo. No debe incluirse dentro del mismo ZIP porque eso vuelve autorreferencial el procedimiento.

```bat
uv run --locked python -m tools.baseline.write_external_checksum write "<ruta-del-handoff.zip>"
uv run --locked python -m tools.baseline.write_external_checksum check "<ruta-del-handoff.zip>"
```

El resultado esperado es:

```text
<ruta-del-handoff.zip>
<ruta-del-handoff.zip>.sha256.txt
```

La herramienta rechaza ZIP que todavía contengan un sidecar de handoff interno.

## 17. Auditoría de autoría del release

Antes del PR final hacia `main` se genera evidencia completa desde el tag anterior:

```bat
uv run --locked python -m tools.git.check_authorship audit-range --base v0.4.0 --head HEAD --mode release --report _ci/authorship-release.json
```

El reporte debe quedar en `PASS`, listar todos los authors y committers y no contener identidades denegadas ni `Co-authored-by` no autorizados. Los commits históricos alcanzados hasta `cdb85b968a33b303d569a978c65c6e6e44b2080e` se evalúan con la allowlist histórica; los posteriores exigen la identidad personal canónica autorizada o la excepción estricta de merge creada por GitHub.

## Distribución Windows candidata a release

El workflow `Windows portable` debe ejecutarse con `release_candidate=true`. La evidencia aceptada exige:

- `SIGNING.json.status = SIGNED` y verificación Authenticode;
- `ANTIVIRUS.json.status = PASS` mediante Microsoft Defender;
- ZIP y sidecar SHA-256 externo consistentes;
- `CHECKSUMS.sha256` completo, SBOM SPDX y provenance del commit;
- smoke del EXE desde ruta con espacios y acentos, con workspace externo;
- ausencia de Python, uv, Git, PowerShell, privilegios administrativos y raw inputs como requisitos del operador.

El artifact descargado desde GitHub Actions se prueba en un usuario Windows limpio antes de asociarlo a la release.
