# Registro de cambios

Todos los cambios relevantes del producto se documentan en este archivo. El proyecto utiliza versionado semántico para la aplicación y versionado independiente para sus schemas.

## [Unreleased]
### Runtime y operación Windows
- inicializa UTF-8 estricto, gobierna procesos hijos e I/O sin reemplazos, usa pywin32 para Excel COM y separa corridas, packages, logs y exports en un workspace externo.
- incorpora ZIP Windows x64 portable con runtime Flet/Python embebido, recursos contractuales autorizados, firma opcional de desarrollo, gate Authenticode/Defender de release, SBOM, provenance, checksums y smoke sin entorno de desarrollo.
### Lifecycle y operación multiperíodo
- separa cálculo, validez económica, performance, elegibilidad, publicación y package mediante registros inmutables; permite reevaluar performance sin recalcular MA/DVC;
- incorpora batches secuenciales reanudables, catálogo humano, aliases `latest/current/published`, apertura directa de artefactos y `finalize range` con índice/package consolidado.
### Fachada y presentación
- incorpora `AppFacade`, requests tipados, modelos de vista inmutables y eventos estructurados para compartir casos de uso entre CLI y GUI;
- mantiene Typer/Rich como interfaz estable y mueve el renderizado a `presentation/cli/`, sin subprocess hacia la propia CLI ni dependencia Flet anticipada;
- define navegación, estados, flujos, incidencias y wireframes de la aplicación de escritorio.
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

### GUI Flet Material Design 3

- Se incorpora una aplicación de escritorio Flet fijada en versión reproducible.
- CLI y GUI consumen `AppFacade`; la CLI Typer/Rich permanece como interfaz productiva de primera clase.
- Se agregan navegación responsive, dashboard, ejecución guiada, progreso no bloqueante, historial, resultados, publicación y diagnóstico.
- Se incorporan pruebas headless, arquitectura de presentación y comando de diagnóstico `ma-dvc-gui --check`.
