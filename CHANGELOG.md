# Registro de cambios

Todos los cambios relevantes del producto se documentan en este archivo. El proyecto utiliza versionado semántico para la aplicación y versionado independiente para sus schemas.

## [0.5.1] - 2026-09-07

### Cambiado

- Perfil `cne_parameters_3dp_v1`: promedios CPI base y mensual, precio indexado y cinco productos por PMMe redondeados a tres decimales antes de aplicarse, con `ROUND_HALF_UP`.
- El reporte MA y el informe oficial muestran los parámetros efectivamente aplicados con tres decimales; se conserva la precisión de CMg, MAi, energía y DVC.
- El template continúa como recurso del reporte, no como fuente del motor económico. La copia de ejecución se sincroniza con Python y el control Excel conserva fórmulas independientes.
- Cambios exclusivamente estéticos del template registrados mediante huella binaria y equivalencia de contenido/fórmulas.

### Compatibilidad

- Los contratos históricos sin política explícita conservan `legacy_full_precision_v1`; no se reescriben goldens ni corridas publicadas.
- Las corridas nuevas pueden cambiar MA/DVC. Se incorpora un comparador de impacto que mantiene insumos/energía y explica el delta, en lugar de exigir igualdad contra v0.5.0.

## [Unreleased]

Sin cambios posteriores a `v0.5.0`.

## [0.5.0] — 2026-09-03

### Producto e interfaces

- incorpora GUI Flet Material Design 3 y conserva la CLI Typer/Rich sobre la misma `AppFacade`;
- agrega dashboard, preflight, progreso y logs incrementales, historial, resultados, publicaciones y diagnóstico;
- mantiene modo claro/oscuro, edición estable de períodos y estados operacionales accionables.

### Cálculo, DVC CNE e informe oficial

- conserva el baseline económico `2026S1` y la paridad exacta GUI/CLI de julio;
- mantiene identidad por distribuidora, bloque, código CNE, suministrador y zona hasta la valorización DVC;
- incorpora hojas `MA_15min_Z2/Z3`, gráficos y desglose CNE directamente en el Excel oficial, sin edición manual.

### Lifecycle y operación multiperíodo

- separa cálculo, validación económica, performance, elegibilidad, publicación y package mediante registros inmutables;
- permite reevaluar performance sin recalcular MA/DVC;
- agrega batches secuenciales, checkpoints, reanudación, aliases `latest/current/published` y finalización idempotente por mes o rango.

### Windows, trazabilidad y calidad

- usa workspace externo, UTF-8 estricto y política de rutas Windows sin depender de configuración manual;
- distribuye ZIP Windows x64 portable sin Python, `uv`, Git, PowerShell ni privilegios administrativos;
- exige checksums, SBOM, provenance, Microsoft Defender, UAT sanitizado, autoría y gates completos de release; Authenticode se usa cuando existen credenciales institucionales.

## [0.4.10] — 2026-08-27
### Códigos contractuales e informe oficial
- reconstruye `codigo_cne` desde contexto confiable, homologa aliases y valida contra una whitelist literal de 24 códigos; las ambigüedades bloquean la corrida y quedan auditadas;
- incorpora trazabilidad fuente→canónica, nombres genéricos de hojas, nota económica DVC, orden operativo, autoajuste gobernado y gráficos MA con bandas PMMe;
- elimina del modelo y de los artefactos la denominación legal inferida de concesionaria, conservando sólo identificadores contractuales verificables;
- mantiene inalterados energía equivalente, MA y DVC mensual respecto de `0.4.9`.

## [0.4.9] — 2026-08-27
### Informe oficial
- incorpora hojas `MA_15min_Z2/Z3` con gráficos automáticos, DVC CNE por bloque/código/suministrador y consolidado final por distribuidora;
- aplica zoom 80 %, cuadrícula desactivada, formatos oficiales y DVC final rojo sin alterar la precisión subyacente;
- incorpora un gate estructural/visual y bloquea packages que requieran edición manual.
### Compatibilidad
- no modifica precio indexado, CMg, PCi, MA, FR, pérdidas, modulación ni DVC; mantiene el baseline económico 2026S1.

## [0.4.0] — 2026-08-09

### Agregado

- CLI instalable `ma-dvc` para configuración, diagnóstico, planificación, ejecución, validación, verificación, publicación, empaquetado y exportación compatible;
- perfiles tipados de contrato y licitación;
- motor Python de precio indexado, PCi y MAi a 15 minutos;
- motor DVC modular a 15 minutos con consolidación horaria posterior;
- calendario operacional para días de 23, 24 y 25 horas;
- artefactos canónicos y JSON Schemas versionados;
- corridas inmutables con content store, manifests, lineage y SHA-256;
- validación formal y verificación post-sellado;
- publicación explícita y puntero `current.json`;
- paquete oficial único, values-only, verificable y reproducible;
- inventario de inputs, source archive, wheel, lockfile y SBOM;
- suites Windows/Linux, cobertura y benchmarks;
- baseline económico 2026S1.

### Cambiado

- Excel deja de ser motor productivo y queda como reporte/control independiente;
- la granularidad productiva es 15 minutos antes de cualquier consolidación;
- parámetros críticos se derivan desde configuración tipada;
- la salida oficial se origina exclusivamente desde `runs/_published`;
- la compatibilidad `v0.3` se genera como exportación explícita.

### Rendimiento

- eliminación de renormalización repetida en el reporte DVC;
- escritura Excel streaming y backend `lxml`;
- fast paths para retiros asignados, energía en punto de compra y DVC;
- protocolo formal cold/warm frente a `v0.3.1`.


### Documentación y gobernanza

- documentación consolidada alrededor de un README breve y una guía operativa única;
- políticas de publicación, replicabilidad, UAT, release, seguridad y contribución;
- checker automático de documentos y enlaces;
- eliminación de documentación intermedia y componentes históricos del árbol distribuible.

### Seguridad e integridad

- snapshots direccionados por contenido;
- ZIP determinista y extracción segura;
- límites de miembros, tamaño y compresión;
- rechazo de rutas personales, symlinks y archivos inesperados;
- dependencias bloqueadas y SBOM SPDX.

## [0.3.1] — 2026-08-06

### Mantenimiento

- actualización de pérdidas zonales definitivas del primer semestre de 2026;
- actualización de plantilla MA e índices aplicables;
- exclusión de entregables externos del repositorio;
- baseline técnico 2026S1;
- versión declarada `0.3.1`;
- cierre operacional de enero a junio de 2026.

### Baseline 2026S1

```text
horas operacionales         4345
energía equivalente total   669164.779384948349 MWh
DVC total                   -15145795.443761174676 US$
```

La baseline es una referencia técnica interna, no una aprobación regulatoria.
