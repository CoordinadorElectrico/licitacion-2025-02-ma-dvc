# Publicación de resultados

## 1. Propósito
Este documento define cómo una corrida validada se convierte en publicación vigente y en un paquete oficial verificable. Publicar no significa copiar manualmente archivos desde `reports/`: el proceso se origina siempre en una corrida inmutable.

## 2. Estados y artefactos
```text
cálculo en ejecución
  → corrida sellada COMPLETED
  → validación económica + evaluación de performance
  → decisión de elegibilidad
  → publicación inmutable + package verificado
```
| Elemento | Ubicación |
|---|---|
| corrida | `runs/<contract>/<YYYYMM>/<run_id>/` |
| publicación | `runs/_published/<contract>/<YYYYMM>/<run_id>/` |
| puntero vigente | `runs/_published/<contract>/<YYYYMM>/current.json` |
| paquete | `packages/official/<contract>/<YYYYMM>/` |

## 3. Criterios de publicación
El manifest sellado describe el cálculo y no se reabre. La elegibilidad se decide mediante registros append-only: `EconomicValidationRecord`, `PerformanceAssessmentRecord` y `PublicationEligibilityDecision`. Se exige cálculo completo, verificación PASS, economía válida, performance aprobada, Git limpio, inputs inmovilizados y policy coherente. Las corridas `VALIDATED` de versiones anteriores continúan soportadas.

## 4. Verificación previa
```bat
ma-dvc verify "runs\<contract>\<YYYYMM>\<run_id>"
ma-dvc validate run <periodo> --contract <contract> --run <run_id>
ma-dvc performance assess <periodo> --contract <contract> --run <run_id>
```
No publique si economía o performance quedan FAIL. Reevaluar performance no ejecuta etapas económicas.

## 5. Finalizar y publicar
```bat
ma-dvc finalize run <periodo> --contract <contract> --run <run_id>
ma-dvc finalize range <inicio> <fin> --contract <contract> --batch <batch_id>
```
El servicio usa los `run_id` exactos del batch, verifica, valida, publica y empaqueta cada mes; luego crea un índice/package de rango con hashes mensuales, resumen MA/DVC y desglose CNE. Repetirlo reutiliza evidencia válida y nunca modifica una corrida sellada.

## 6. Reemplazo de una publicación
Para reliquidar o corregir un período:

1. registrar el `run_id` vigente;
2. ejecutar una corrida nueva con inputs/configuración aprobados;
3. comparar resultados canónicos y explicar diferencias;
4. validar y verificar;
5. publicar la nueva corrida;
6. conservar ambas publicaciones;
7. verificar `supersedes_run_id` y `current.json`.

No se sobrescribe un ZIP anterior ni se renombra como “definitivo” sin identidad nueva.

## 7. Paquete oficial único

```bat
ma-dvc package <periodo> --contract <contract> --run <run_id>
```

No existe `--audience`. El mismo artefacto técnico se entrega a los destinatarios autorizados. La gestión de acceso ocurre fuera del ZIP.

El empaquetador exige:

- publicación vigente;
- policy y schemas capturados por la corrida;
- Git del empaquetador limpio;
- manifest de cálculo y publicación válidos;
- ausencia de rutas locales y archivos prohibidos.

## 8. Informe oficial

El Excel se construye desde resultados existentes. Hojas:

```text
Portada
Resumen
Metodologia
DVC_Contratos
MA_15min_Z2
MA_15min_Z3
Parametros
Asignacion_Energia
Asignacion_DX
Factores_FR
Factores_Perdidas
Modulacion
MA_Horario
DVC_Bloques
DVC_Distribuidoras
Normalizacion_Codigos
DVC_Horario
DVC_15min
Energia_Equivalente
Controles
Fuentes
Manifiesto
```

Características:

- values-only;
- sin fórmulas productivas;
- parámetros y fuentes visibles;
- resultados por zona y total;
- controles y hashes;
- gráficos automáticos de CMg/PCi/precio y MA para Z2/Z3, más DVC contractual por bloque, código, suministrador y distribuidora;
- zoom 80 %, cuadrícula desactivada, formatos oficiales y gate que impide empaquetar un workbook que requiera edición manual;
- identidad de corrida/publicación/paquete.

## 9. Seguridad del paquete

Se rechaza:

- `..`, rutas absolutas o Windows drives;
- symlinks y miembros duplicados;
- archivos inesperados;
- `.git`, `.venv`, legacy, backups o caches;
- inputs raw;
- rutas personales dentro de textos;
- tamaños o ratios de compresión fuera de política;
- hash distinto del manifest.

Los resúmenes internos se sanitizan para distribución externa. Los datos económicos permanecen ligados a la publicación mediante hashes de fuente.

## 10. Verificación del paquete

```bat
ma-dvc verify "<paquete>.zip"
```

También debe comprobarse el sidecar:

```bat
uv run --locked python -c "import hashlib,pathlib; z=pathlib.Path(r'<paquete>.zip'); s=pathlib.Path(r'<paquete>.zip.sha256'); observed=hashlib.sha256(z.read_bytes()).hexdigest(); expected=s.read_text(encoding='utf-8').split()[0]; assert observed==expected,(observed,expected); print('PASS SHA-256 · '+observed)"
```

## 11. Reproducibilidad

Dos construcciones del mismo paquete, desde la misma publicación y commit del empaquetador, deben producir el mismo SHA-256.

```bat
ma-dvc package <periodo> --contract <contract> --run <run_id>
ma-dvc package <periodo> --contract <contract> --run <run_id> --output-dir <otro_destino>
```

Compare `archive_sha256` de ambos resultados.

## 12. Entrega

El handoff mínimo incluye:

- ZIP oficial;
- sidecar `.sha256`;
- `run_id` y `publication_id`;
- commit/tag del cálculo;
- SHA-256 del paquete;
- estado de validación;
- nota de alcance y confidencialidad;
- canal autorizado para obtener inputs restringidos, si aplica.

No se envían archivos sueltos fuera del ZIP como sustituto del entregable.

## 13. Retención

Conservar fuera de Git:

- paquete y sidecar;
- JSON de publicación/empaquetado;
- evidencia de validación;
- comparación con publicación anterior;
- aprobación institucional;
- registro de destinatarios cuando la política lo requiera.

Conservar dentro de `runs/_published` las publicaciones históricas y el puntero vigente.

## 14. Carácter del resultado

El software y el paquete aportan trazabilidad y reproducibilidad. No constituyen por sí mismos un pronunciamiento regulatorio ni reemplazan la aprobación que corresponda a CNE, Coordinador u otra autoridad.

La distribución se rige por [NOTICE.md](../NOTICE.md). La replicación se documenta en [REPLICABILIDAD_EXTERNA.md](REPLICABILIDAD_EXTERNA.md).

## Publicación desde GUI y CLI

La pantalla **Publicar** y `ma-dvc finalize run` ejecutan el mismo servicio idempotente. La corrida técnica no se modifica: validación, performance, elegibilidad, publicación y package son registros separados. El catálogo conserva simultáneamente `latest`, `current` y `published`, por lo que un recálculo no desplaza automáticamente la publicación vigente.
