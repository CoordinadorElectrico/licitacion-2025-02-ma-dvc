# Registros de decisiones de arquitectura

Los ADR documentan decisiones técnicas relevantes, su contexto, alternativas y consecuencias. Son historia deliberada del producto, no manuales operativos.

## Estados

```text
proposed
accepted
implemented
superseded
rejected
```

Un ADR implementado no se reescribe para ocultar su contexto. Una decisión nueva que lo reemplaza crea otro ADR y lo marca como `superseded`.

## Índice

| ADR | Decisión | Estado |
|---|---|---|
| [0001](0001-motor-calculo-python.md) | Python como motor contractual; Excel como control | implemented |
| [0002](0002-calendario-operacional.md) | identidad temporal operacional | implemented |
| [0003](0003-politica-insumos-binarios.md) | política de datos/binarios | implemented |
| [0004](0004-esquemas-salida-versionados.md) | artefactos canónicos versionados | implemented |
| [0005](0005-ejecuciones-inmutables.md) | runs inmutables y publicación explícita | implemented |
| [0006](0006-politica-compatibilidad.md) | compatibilidad explícita y retiro de históricos | implemented |
| [0007](0007-paquete-oficial-unico.md) | paquete oficial único desde publicación vigente | implemented |
| [0008](0008-documentacion-y-gobernanza.md) | documentación consolidada y gobernada | implemented |

## Cuándo crear un ADR

Cree un ADR para decisiones sobre:

- metodología o granularidad;
- fuente de verdad;
- calendarios y signos;
- schemas y compatibilidad;
- inmutabilidad y publicación;
- distribución de datos;
- seguridad;
- tecnologías difíciles de sustituir;
- soporte productivo de otra licitación.

No cree ADR para una corrección local, actualización editorial o implementación ya determinada por una decisión existente.
