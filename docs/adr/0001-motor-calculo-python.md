# ADR 0001 — Motor económico en Python

- **Estado:** implemented
- **Fecha:** 2026

## Contexto

La implementación anterior dependía de fórmulas Excel para partes del cálculo MA. Esto dificultaba pruebas exhaustivas, ejecución multiplataforma y trazabilidad de precisión.

## Decisión

Precio indexado, PCi, MAi, energía equivalente y DVC se calculan en Python. Excel se usa para presentación y control opcional.

Reglas:

- `Decimal` en magnitudes contractuales;
- parámetros desde configuración tipada;
- funciones de dominio puras;
- artefactos canónicos antes del reporte;
- validación independiente de Excel;
- ningún valor oficial se obtiene recalculando el workbook.

## Consecuencias

Positivas:

- tests de bordes e invariantes;
- ejecución Windows/Linux;
- reproducción sin Excel;
- menor dependencia de idioma/versión de Office;
- trazabilidad del código.

Costos:

- mantener el reporte separado del motor;
- conservar controles de paridad durante migraciones;
- documentar toda diferencia respecto de hojas históricas.

## Alternativas rechazadas

- mantener Excel como motor;
- reescribir el proceso en VBA;
- usar un evaluador genérico de fórmulas Excel.

## Validación

Golden 2026S1, tests unitarios, integración, comparación formal de rendimiento y paquete oficial values-only.
