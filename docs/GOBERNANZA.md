# Gobernanza del producto

## 1. Objetivo

Este documento define responsabilidades, decisiones, cambios, soporte, retención y condiciones mínimas para operar y distribuir `licitacion-2025-02-ma-dvc`.

La gobernanza técnica no sustituye las atribuciones institucionales, contractuales o regulatorias.

## 2. Roles

| Rol | Responsabilidad mínima |
|---|---|
| propietario institucional | autorizar uso, distribución, licencia, soporte y clasificación de información |
| responsable técnico | arquitectura, mantenimiento, revisión de cambios y releases |
| operador | preparar inputs, ejecutar, validar, publicar y custodiar evidencia |
| revisor metodológico | revisar fuentes, fórmulas, parámetros, signos y resultados |
| revisor de datos | confirmar versiones, hashes, cardinalidades y calidad de inputs |
| revisor TI/seguridad | CI, dependencias, vulnerabilidades, integridad y distribución |
| destinatario autorizado | usar el paquete según autorización y resguardar datos |

Una misma persona puede ejercer más de un rol mientras exista separación de evidencias y revisión proporcional al riesgo.

## 3. Propiedad y licencia

Hasta que exista una decisión institucional expresa:

- la titularidad se entiende sujeta a las políticas, contratos y normativa aplicables al Coordinador Eléctrico Nacional;
- la disponibilidad del repositorio no concede licencia implícita;
- no se autoriza publicación abierta, sublicencia o redistribución por defecto;
- `NOTICE.md` es el aviso vigente;
- la creación de un archivo `LICENSE` requiere aprobación institucional y revisión jurídica.

La Fase de release no puede declarar una licencia que no haya sido aprobada.

## 4. Clasificación de información

### 4.1 Versionable

```text
código
configuración contractual estructural
documentación
schemas
tests
templates aprobadas
maestros y referencias autorizados
```

### 4.2 No versionable

```text
inputs mensuales
CMg y balances brutos
corridas
reportes generados
paquetes oficiales
logs operativos
evidencia de benchmarks
credenciales y secretos
```

### 4.3 Distribución externa

El paquete oficial aplica minimización:

- resultados y parámetros necesarios;
- inventario de inputs por hash;
- software y schemas;
- sin datos brutos ni rutas personales.

La clasificación final de cada entregable debe confirmarse institucionalmente.

## 5. Fuente de verdad

| Materia | Fuente autoritativa |
|---|---|
| metodología | fuentes normativas/contractuales + especificación aprobada |
| parámetros | perfiles TOML y referencias versionadas |
| cálculo | motor Python y artefactos canónicos |
| estado de corrida | `run_manifest.json` sellado |
| publicación vigente | `runs/_published/.../current.json` |
| entregable | ZIP oficial + sidecar SHA-256 |
| dependencia | `uv.lock` |
| schema | modelos tipados + JSON Schema generado |
| historial de cambios | Git + PR + `CHANGELOG.md` |

Excel no es fuente productiva del cálculo.

## 6. Gestión de cambios

### 6.1 Clasificación

| Tipo | Ejemplo | Requisitos |
|---|---|---|
| documental | aclaración sin semántica | review, links y docs check |
| presentación | estilo de Excel | tests de cero fórmulas y paridad económica |
| dato de referencia | CPI o modulación | fuente, hash, vigencia, config check y nueva corrida |
| contractual | precio, PMMe, zonas | fuente formal, ADR, tests, golden y aprobación |
| schema compatible | campo opcional | minor del schema y tests |
| schema incompatible | clave/unidad/nombre | major, migración y comunicación |
| motor económico | fórmula o signo | fuente, ADR, regresión completa, UAT y release explícito |
| seguridad | validación ZIP, dependencias | análisis de riesgo, tests y advisory si aplica |

### 6.2 Proceso

```text
rama desde dev limpio
→ cambio acotado
→ tests y documentación
→ PR hacia dev
→ CODEOWNERS
→ CI · gate
→ Create a merge commit
→ CI post-merge
```

No se hacen commits directos en `dev` o `main`. El merge commit conserva los commits temáticos revisados de la rama y debe ser creado por GitHub conforme a la política de servicio.

### 6.3 Autoría y contribuciones asistidas

La identidad activa para commits nuevos es:

```text
Alvaro Arteaga <arteaga.alvaro@outlook.com>
```

Las identidades personales usadas antes del commit de enforcement se mantienen únicamente como historia aceptada. No habilitan commits nuevos.

Los merge commits creados por GitHub pueden usar:

```text
Autor: Alvaro Arteaga <83927256+AlvaroArteaga@users.noreply.github.com>
Committer: GitHub <noreply@github.com>
```

Esa excepción solo es válida para commits con al menos dos padres y asunto `Merge pull request...`, `Merge release: ...` o `release: publicar MA/DVC v...`. No autoriza commits regulares de servicio, squash commits ni autores automatizados.

La contribución asistida por IA puede producir código, patches, análisis e instrucciones. El commit final del repositorio debe ser creado y revisado bajo una identidad humana autorizada. No se permiten como author, committer ni `Co-authored-by` identidades como `OpenAI`, `Codex`, `Phase 11 Builder`, `test`, dominios `example.invalid` u otros agentes no autorizados.

La política ejecutable está en `config/governance/authorship.toml`. Los hooks comprueban la identidad local antes del commit y el rango saliente antes del push; la CI audita los commits del PR y genera evidencia acumulada desde `v0.4.0`.

## 7. ADR

Se crea un ADR cuando cambia una decisión difícil de revertir:

- fuente de verdad;
- granularidad;
- calendario;
- schemas;
- inmutabilidad;
- compatibilidad;
- publicación/paquete;
- tratamiento de datos o seguridad.

Un ADR aceptado no se reescribe para ocultar historia. Puede marcarse `superseded` y enlazar el nuevo ADR.

## 8. Versionado y release

### Aplicación

SemVer:

```text
major  incompatibilidad pública o metodológica
minor  capacidad compatible relevante
patch  corrección compatible
```

### Schemas

Versionado independiente por artefacto. La versión de la aplicación no reemplaza la versión del schema.

### Release

Para publicar una release estable se exige:

```text
[ ] Fase documental y gobernanza cerrada
[ ] UAT aprobada
[ ] CI dev/main verde
[ ] licencia o aviso institucional aprobado
[ ] canal de soporte confirmado
[ ] canal de vulnerabilidades confirmado
[ ] package final regenerado desde el tag
[ ] CHANGELOG final
[ ] tag firmado o protegido según política
[ ] release notes revisadas
```

## 9. Soporte

El soporte técnico cubre:

- instalación reproducible;
- interpretación de errores de la aplicación;
- defectos de software;
- documentación y schemas;
- verificación de paquetes.

No constituye:

- interpretación regulatoria vinculante;
- aprobación de inputs de terceros;
- pronunciamiento de la CNE;
- certificación de resultados fuera del proceso institucional.

El contacto vigente está en `AUTHORS.md` y `SECURITY.md`. Antes de distribución amplia se recomienda reemplazar contactos personales por un canal institucional de rol.

## 10. Vulnerabilidades

Los reportes de seguridad se gestionan privadamente según [`SECURITY.md`](../SECURITY.md). No se publican detalles explotables antes de una corrección coordinada.

## 11. Dependencias

- dependencias fijadas en `uv.lock`;
- SBOM en el paquete oficial;
- actualizaciones por PR;
- revisión de changelog y compatibilidad;
- tests completos Windows/Linux;
- no se actualiza una dependencia durante una corrida oficial;
- una vulnerabilidad crítica puede originar release de parche y supercesión de packages.

## 12. Retención

Mínimo técnico recomendado:

| Evidencia | Retención |
|---|---|
| publicación y manifest | no eliminar automáticamente |
| ZIP oficial y sidecar | según política documental, preservando versiones reemplazadas |
| inputs de una publicación | según obligación institucional y capacidad de réplica |
| logs de corrida | junto con la corrida mientras sea auditable |
| runs fallidos | política operativa; preservar si sustentan un incidente |
| evidencia CI | al menos hasta cierre del release/PR |
| benchmark formal | junto con evidencia de la versión |

La política institucional puede exigir plazos superiores. Una limpieza nunca debe borrar una publicación vigente.

## 13. Supercesión y correcciones

Una publicación reemplazada:

- no se borra;
- conserva su SHA y manifest;
- se vincula desde la nueva;
- se marca en el registro de entrega;
- se comunica a destinatarios si fue distribuida.

## 14. Referencias del baseline 2026S1

La release `v0.4.0` mantiene la huella histórica en `reference_state_drift.json` y el cierre técnico para regresión de software en `reference_state_resolution_v0.4.0.json`.

La aceptación conserva exactamente los archivos liberados y sus snapshots de enero–junio. No declara aprobación regulatoria ni sustituye evidencia institucional externa de procedencia. Cualquier deriva adicional debe fallar y tramitarse mediante PR explícito.

## 15. Responsabilidad sobre resultados

El software produce resultados conforme a inputs y configuración. La aceptación oficial requiere revisión de:

- procedencia de datos;
- aplicabilidad de referencias;
- configuración contractual;
- controles formales;
- integridad post-sellado;
- autorización de publicación.

Un resultado técnicamente reproducible puede seguir siendo no publicable por razones institucionales o de fuente.

## 16. Documentación

La documentación vigente se limita a los documentos enlazados desde `README.md`. Se eliminan documentos intermedios cuando su contenido queda consolidado.

Reglas:

- no crear diarios de fase dentro del producto;
- no duplicar fórmulas;
- no dejar rutas personales;
- ejemplos con valores controlados;
- comandos ejecutables desde Windows CMD cuando corresponda;
- cambios de comportamiento acompañados por actualización documental;
- checker de documentación obligatorio en pre-commit y CI.

## 17. Decisiones institucionales pendientes para release externo

Deben resolverse antes de una publicación abierta o entrega generalizada del repositorio:

```text
[ ] licencia o modalidad jurídica de uso
[ ] titularidad y leyenda de copyright aprobadas
[ ] canal institucional de soporte
[ ] canal institucional de vulnerabilidades
[ ] alcance de garantías y exclusión de responsabilidad
[ ] clasificación de inputs y resultados
[ ] política de retención
[ ] autorización de publicación del código
[ ] destinatarios y canal de distribución
```

Mientras estén pendientes, se mantiene el aviso restrictivo de `NOTICE.md`.

## Releases y conservación de historia

La auditoría final cubre `v0.4.0..release_sha`. Las ramas `release/*` admiten únicamente ajustes finales de la versión revisada. La distribución de GitHub Release proviene del tag e incluye checksum externo, SBOM, provenance y antivirus PASS. Authenticode es opcional cuando no hay credenciales institucionales; su estado se informa sin simular firma.
