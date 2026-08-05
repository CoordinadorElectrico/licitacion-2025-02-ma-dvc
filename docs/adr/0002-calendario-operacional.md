# ADR 0002 — Calendario operacional como identidad temporal

**Estado:** aceptada para implementación en `v0.4.0`
**Fecha:** 2026-08-05
**Responsable:** Álvaro Arteaga

---

## Contexto

Los datos eléctricos utilizados por el proceso pueden representar días con 23, 24 o 25 horas operacionales. Un timestamp civil no identifica de forma suficiente una hora repetida y puede inducir el colapso de intervalos distintos.

La versión `v0.3.1` introdujo `intervalo_operacional` para resolver abril de 2026 y evitar que la hora 25 se confundiera con la hora 1 del día siguiente.

Actualmente la lógica de calendario está duplicada en varios scripts y existe una utilidad común que no es utilizada de manera uniforme.

## Decisión

La identidad temporal canónica del sistema será el calendario operacional.

Para un intervalo:

```text
fecha_operacional + hora_operacional + cuarto_hora
```

La representación serializada será:

```text
intervalo_operacional = {yyyymmdd}_{hh}_{q}
```

Para una hora:

```text
fecha_operacional + hora_operacional
```

Los timestamps serán auxiliares y nunca la clave primaria productiva.

## Reglas

1. `cuarto_hora` pertenece a `1..4`;
2. `hora_operacional` puede pertenecer a `1..25` según el mes y la fuente;
3. no se generan horas sintéticas;
4. no se colapsan horas repetidas;
5. `hora_mes_operacional` se deriva de las horas observadas;
6. los meses normales se calculan desde el calendario gregoriano;
7. la configuración declara solo excepciones o reglas especiales, no todos los meses normales;
8. las métricas de calendario se generan desde una única implementación de dominio;
9. todos los cruces de 15 minutos utilizan `intervalo_operacional`;
10. toda salida horaria conserva `fecha_operacional` y `hora_operacional`.

## Ubicación objetivo

La única implementación residirá en:

```text
src/licitacion_2025_02/domain/calendar.py
```

Los scripts no podrán implementar versiones locales de la misma regla.

## Consecuencias positivas

- soporte correcto de días de 23 y 25 horas;
- claves determinísticas;
- conciliación temporal explícita;
- menor riesgo de duplicación o pérdida de energía;
- posibilidad de tests aislados.

## Consecuencias negativas

- necesidad de adaptar schemas históricos;
- timestamps pueden quedar nulos para horas ambiguas;
- consumidores externos deberán comprender la hora operacional.

## Alternativas consideradas

### Timestamp con zona horaria y `fold`

Puede representar ambigüedad civil, pero no coincide necesariamente con la numeración operacional informada por las fuentes y complica la interoperabilidad CSV.

### Correlativo mensual como clave

Rechazado porque depende del conjunto completo de datos y no es estable para identificar un intervalo fuera de contexto.

## Validación

Se implementarán pruebas para:

- mes normal;
- día de 25 horas;
- día de 23 horas;
- ausencia de duplicados;
- no colapso entre `20260404_25_1` y `20260405_01_1`;
- no creación de una hora faltante.
