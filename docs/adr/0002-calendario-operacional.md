# ADR 0002 — Calendario operacional como identidad temporal

- **Estado:** implemented
- **Fecha:** 2026

## Contexto

El sistema eléctrico chileno presenta días operacionales de 23, 24 o 25 horas. Un timestamp civil puede ser ambiguo o inexistente durante cambios de hora.

## Decisión

La clave productiva intervalar es:

```text
fecha_operacional + hora_operacional + cuarto_hora
```

La clave horaria es `fecha_operacional + hora_operacional`. Los timestamps son auxiliares.

## Reglas

- hora 25 distinta de hora 1 del día siguiente;
- no crear horas faltantes sintéticas;
- contar horas desde datos/calendario;
- rechazar intervalos duplicados;
- usar el mismo calendario en MA, retiros, DVC y validación;
- registrar excepciones en `config/calendar/exceptions.toml`.

## Consecuencias

- cruces robustos en meses DST;
- schemas explícitos;
- mayor cantidad de campos temporales;
- consumidores deben entender hora operacional.

## Alternativas rechazadas

- timestamp con `fold` como clave única;
- correlativo mensual sin fecha/hora legible;
- asumir 24 horas por día.
