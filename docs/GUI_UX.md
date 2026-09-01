# Experiencia de usuario y contrato de presentación

## 1. Propósito

Este documento define la experiencia de escritorio de `MA/DVC · Licitaciones de Suministro` y el contrato técnico que comparten la CLI actual y la interfaz Flet. No describe una segunda implementación del cálculo: ambas presentaciones consumen los mismos casos de uso, estados, eventos y modelos de vista.

La CLI permanece como interfaz estable para automatización, diagnóstico, soporte y operación avanzada. La aplicación gráfica agrega una experiencia guiada para usuarios que no necesitan conocer Python, Git ni la estructura del repositorio.

## 2. Decisiones obligatorias

1. `cli.py` y Flet son adaptadores pares; ninguno contiene reglas económicas.
2. La GUI no ejecuta `ma-dvc` como subprocess ni interpreta texto Rich.
3. `AppFacade` es el punto de entrada compartido a los casos de uso de aplicación.
4. Los requests son objetos tipados e inmutables.
5. Los resultados llegan como modelos de vista serializables e inmutables.
6. Las operaciones largas publican eventos estructurados de progreso e incidencias.
7. Rich pertenece exclusivamente a `presentation/cli/`.
8. Flet pertenecerá exclusivamente a `presentation/gui/`.
9. Los artefactos, manifests y estados de dominio siguen siendo la fuente de verdad.
10. La CLI conserva comandos, argumentos, opciones, códigos de salida y JSON compatibles.

## 3. Estructura de presentación

```text
Typer + Rich ───────┐
                    │
                    ├── AppFacade ── aplicación ── dominio ── infraestructura
                    │       │
Flet + Material 3 ──┘       ├── requests tipados
                            ├── view models inmutables
                            └── eventos estructurados
```

Responsabilidades:

| Componente | Responsabilidad | No debe hacer |
|---|---|---|
| `AppFacade` | Seleccionar contrato, ejecutar casos de uso y mapear respuestas | importar Typer, Rich o Flet |
| `events.py` | Definir progreso, severidad, secuencia y contexto | decidir colores o widgets |
| `view_models.py` | Entregar estado listo para presentar | acceder al filesystem o recalcular resultados |
| `presentation/cli/` | Parsear entrada Typer y renderizar con Rich | instanciar orquestadores económicos |
| `presentation/gui/` | Navegación, widgets y estado visual | ejecutar la CLI o duplicar workflows |

Los comandos forenses o de compatibilidad que aún no son necesarios para la experiencia gráfica pueden permanecer como adaptadores CLI directos. Su migración futura debe preservar su contrato público y no bloquear la GUI.

## 4. Identidad del producto

```text
Nombre:      MA/DVC · Licitaciones de Suministro
Producto:    aplicación de escritorio técnica
Estética:    Material Design 3, sobria y de alta densidad informativa
Idioma:      español
Plataforma:  escritorio Windows como objetivo primario
```

La interfaz utiliza jerarquía visual, espaciado consistente y estados explícitos. No imita una planilla ni expone parámetros internos como formulario principal.

## 5. Navegación principal

| Ruta | Pantalla | Propósito |
|---|---|---|
| `/` | Inicio | estado operativo y acciones prioritarias |
| `/execute` | Nueva ejecución | preflight, período/rango y ejecución |
| `/runs` | Corridas | catálogo, filtros, aliases y detalle |
| `/results` | Resultados | DVC, MA, controles y artefactos |
| `/publications` | Publicaciones | elegibilidad, publicación y packages |
| `/diagnostics` | Diagnóstico | configuración, inputs, filesystem y entorno |
| `/settings` | Configuración | contrato y workspace, sin editar fórmulas |
| `/about` | Acerca de | versión, commit, licencia y provenance |

La navegación utiliza rutas estables para permitir deep links internos y restaurar la pantalla después de reiniciar la aplicación.

## 6. Shell de escritorio

```text
┌──────────────────────────────────────────────────────────────────────┐
│ MA/DVC · Licitaciones de Suministro          contrato · versión     │
├───────────────┬──────────────────────────────────────────────────────┤
│ Inicio        │ título de pantalla                    acciones       │
│ Nueva         ├──────────────────────────────────────────────────────┤
│ Corridas      │                                                      │
│ Resultados    │ contenido principal                                  │
│ Publicaciones │                                                      │
│               │                                                      │
│ Diagnóstico   │                                                      │
│ Configuración │                                                      │
│ Acerca de     │                                                      │
├───────────────┴──────────────────────────────────────────────────────┤
│ workspace · estado de conexión local · siguiente acción             │
└──────────────────────────────────────────────────────────────────────┘
```

Reglas:

- navegación lateral persistente;
- ancho mínimo de escritorio gobernado;
- contenido central desplazable;
- acción principal única por pantalla;
- acciones destructivas o publicables requieren confirmación;
- versión, contrato y workspace siempre accesibles;
- no ocultar `run_id`, hash o manifest: se muestran en una sección de trazabilidad.

## 7. Inicio

La pantalla inicial presenta:

- contrato activo y vigencia;
- workspace efectivo;
- último período disponible;
- última corrida `current`;
- estado económico, performance, publicación y package;
- DVC del último resultado;
- alertas operacionales;
- versión y commit;
- siguiente acción recomendada.

Acciones prioritarias:

```text
Nueva ejecución
Continuar batch
Abrir último informe oficial
Ejecutar diagnóstico
```

No se muestran métricas decorativas sin una decisión operacional asociada.

## 8. Nueva ejecución

### 8.1 Selección

El operador define:

- contrato;
- período único o rango;
- modo de snapshot;
- batch a reanudar, cuando corresponda;
- opciones avanzadas plegables.

La ejecución por rango es secuencial por defecto.

### 8.2 Preflight

Antes de habilitar `Ejecutar`, se presenta una matriz:

```text
Configuración contractual      PASS
Costos marginales              PASS
Balance de Energía             PASS
Asignación DX                  PASS
Factores de Referenciación     PASS
Pérdidas                       PASS
Modulación                     PASS
Workspace y espacio            WARNING
```

Un `FAIL` bloquea la acción y muestra:

- código;
- mensaje;
- observado;
- esperado;
- acción recomendada;
- ruta de evidencia cuando existe.

### 8.3 Ejecución

La vista de progreso usa las etapas reales:

```text
Preflight → MA → Retiros → Asignación → FR/Pérdidas
→ Energía equivalente → DVC → Controles → Reportes → Sellado
```

Cada etapa muestra estado, inicio, duración, mensaje y evidencia. La interfaz consume `OperationEvent`; no deduce progreso leyendo stdout.

La cancelación solo se ofrece en puntos seguros. Una interrupción conserva batch, logs y checkpoints válidos.

## 9. Corridas

Columnas mínimas:

```text
Período
Fecha/hora local
run_id corto
Aliases
Versión
Commit
Cálculo
Economía
Performance
Publicable
Publicado
Package
DVC
Siguiente acción
```

Filtros:

- contrato;
- período o rango;
- estado;
- publicado/no publicado;
- alias;
- búsqueda por `run_id`.

Acciones de fila:

```text
Ver detalle
Seleccionar current
Abrir informe técnico
Abrir informe oficial
Abrir carpeta
Ver manifest
```

`latest`, `current` y `published` se explican en lenguaje operacional y nunca se implementan mediante symlinks.

## 10. Detalle de corrida

Pestañas:

| Pestaña | Contenido |
|---|---|
| Resumen | estados, DVC, duración y siguiente acción |
| DVC CNE | concesionaria, código, suministrador y bloques |
| MA Z2 | CMg, PCi, precio y MA |
| MA Z3 | CMg, PCi, precio y MA |
| Controles | económicos, integridad y performance separados |
| Artefactos | informes, CSV, manifests y package |
| Trazabilidad | inputs, hashes, versión, Git y lineage |
| Logs | salida técnica con búsqueda y copia |

El resumen no mezcla validez económica con performance. Un resultado económicamente válido y fuera de presupuesto se presenta como dos estados independientes.

## 11. Resultados

La pantalla de resultados prioriza:

1. precio indexado;
2. DVC total y por zona;
3. energía equivalente;
4. desglose CNE;
5. MA Z2/Z3;
6. controles y conciliaciones;
7. accesos a artefactos.

Las tablas grandes se paginan o virtualizan. El detalle quinceminutal completo se abre desde artefactos; no se intenta renderizar millones de celdas simultáneamente.

## 12. Publicaciones y finalización

El flujo guiado conserva la secuencia:

```text
verificar corrida
→ validación económica
→ evaluación de performance
→ elegibilidad
→ publicación
→ package
→ verificación del package
```

Cada paso muestra:

- precondición;
- resultado;
- registro inmutable creado o reutilizado;
- hash;
- bloqueo;
- siguiente acción.

La publicación y el package requieren confirmación. Repetir una operación equivalente debe reutilizar evidencia válida y no duplicar artefactos.

## 13. Diagnóstico y configuración

Diagnóstico muestra los mismos controles que `ma-dvc doctor` y `ma-dvc config check`.

Configuración permite:

- seleccionar contrato instalado;
- visualizar parámetros efectivos;
- seleccionar o preparar workspace;
- abrir rutas de configuración;
- copiar información de diagnóstico.

No permite editar precios, fórmulas, PMMe, bandas, FR o reglas de negocio desde widgets libres.

## 14. Estados visuales

| Estado semántico | Uso |
|---|---|
| neutral | información sin decisión |
| info | operación activa o contexto |
| success | evidencia PASS o acción completada |
| warning | condición revisable que no invalida por sí sola |
| error | operación bloqueada o resultado inválido |

El color nunca es el único indicador. Se combina con texto, icono y código de estado.

## 15. Incidencias

`IncidentViewModel` normaliza errores accionables:

```text
code
title
message
observed
expected
action
tone
```

Una excepción técnica completa queda en logs. La pantalla muestra primero la acción concreta y permite expandir evidencia técnica.

## 16. Eventos y concurrencia

`OperationEvent` contiene:

```text
operation_id
sequence
occurred_at_utc
operation
kind
severity
period
run_id
batch_id
stage
current / total
details
```

Requisitos:

- secuencia monotónica por operación;
- timestamps UTC;
- modelos inmutables;
- callbacks sin dependencia de UI;
- actualización de widgets en el loop de Flet;
- trabajo pesado fuera del hilo de renderizado;
- una operación productiva activa por workspace, salvo evidencia de seguridad distinta.

## 17. Accesibilidad y operación por teclado

- foco visible;
- orden de tabulación coherente;
- etiquetas textuales para iconos;
- contraste suficiente;
- tablas navegables;
- diálogos con acción predeterminada segura;
- copia de `run_id`, hashes y rutas;
- no depender de hover;
- mensajes comprensibles sin inspeccionar consola.

## 18. Contrato de compatibilidad CLI

La extracción de fachada no cambia:

- nombre `ma-dvc`;
- grupos y subcomandos;
- argumentos y opciones públicas;
- JSON de automatización;
- códigos de salida;
- mensajes operacionales esenciales;
- apertura de artefactos;
- ejecución en CMD;
- posibilidad de operar sin GUI.

La CLI sigue siendo la interfaz preferida para CI, scripts, soporte técnico y operación avanzada.

## 19. Pruebas de aceptación de presentación

La suite debe demostrar:

```text
AppFacade no importa Typer, Rich ni Flet
view models y eventos son serializables e inmutables
CLI usa AppFacade en los flujos primarios
CLI no se invoca a sí misma mediante subprocess
comandos y ayudas públicas permanecen disponibles
JSON conserva su contrato
progreso se emite como eventos estructurados
incidencias conservan código y acción
renderizadores Rich no conocen servicios de dominio
Flet no se agrega antes de implementar la GUI
```

La interfaz Flet deberá añadir pruebas de navegación, estado, errores, tareas largas y apertura de artefactos sin reemplazar las pruebas de la fachada.

## 20. Criterio de entrada para implementar Flet

La implementación visual puede comenzar cuando:

- la fachada compartida está tipada y cubierta;
- la CLI consume la fachada en flujos primarios;
- los view models cubren navegación, contratos, ejecución, catálogo y finalización;
- los eventos representan progreso e incidencias;
- la suite CLI mantiene paridad;
- no existe una dependencia circular entre aplicación y presentación.

El diseño visual debe respetar este contrato y no introducir un segundo motor operativo.

## Implementación Flet

La especificación de esta guía quedó materializada mediante:

- navegación lateral en escritorio y barra inferior en ancho compacto;
- sistema visual Material 3 con tema claro y oscuro;
- dashboard con métricas y siguiente acción;
- formularios de ejecución mensual y multiperíodo;
- controlador asíncrono con exclusión de operaciones productivas;
- eventos estructurados, progreso por etapas e incidencias accionables;
- catálogo humano, resultados MA/DVC, desglose CNE paginado y apertura de artefactos;
- finalización, publicación, package y diagnóstico;
- vistas construidas desde estado observable, sin fórmulas ni acceso directo a infraestructura;
- pruebas headless y regla arquitectónica que confina Flet a `presentation/gui`.

La distribución Windows autocontenida, la firma, el runtime portable y el smoke test sin Python se abordan en la etapa de distribución del producto.

## Estados operacionales y retroalimentación

La interfaz distingue de forma explícita:

- `PENDING`: etapa aún no iniciada;
- `RUNNING`: etapa activa;
- `PASS`: etapa completada y respaldada por un artefacto verificable;
- `WARNING`: observación no bloqueante que exige lectura de impacto y acción;
- `FAIL`: bloqueo que impide continuar;
- `DIFERIDO`: control que corresponde al lifecycle posterior al sellado, no una omisión.

El preflight conserva su resultado visible. Si solo existen advertencias, la interfaz informa **Aprobado con advertencias**; nunca utiliza el lenguaje de bloqueo sin un control `FAIL`.

El progreso mensual actualiza las etapas a medida que aparecen sus artefactos. La modulación se muestra como una operación contractual integrada en la valorización DVC. El log visual es incremental y resumido; el log técnico completo permanece en el workspace.

## Artefactos y acciones

La interfaz diferencia:

- **Reporte técnico de cálculo**: disponible al completar la corrida; no es el entregable oficial.
- **Informe oficial**: disponible después de validar, determinar elegibilidad y publicar.
- **Package oficial**: disponible solo después de su verificación.

Los botones oficiales permanecen deshabilitados mientras el lifecycle no los haya producido. Al completar una corrida se muestran `run_id`, DVC total, estado y la siguiente acción.

## Tema visual

El tema claro y el tema oscuro aplican los mismos tokens semánticos a navegación, fondos, tarjetas, textos, tablas, controles, badges y estados. El color nunca es el único indicador: cada estado mantiene texto e iconografía.
