# Baseline económico validado 2026S1

Este directorio contiene la referencia numérica validada internamente de enero a junio de 2026 utilizada para las pruebas de regresión de la versión `v0.4.0`.

## Archivos

- `expected_totals.json`: resultados esperados por mes y acumulados del semestre.
- `reference_state_drift.json`: registro explícito de diferencias preexistentes entre las huellas históricas del baseline y los archivos textuales actualmente versionados.
- `../../../tools/baseline/generar_baseline_2026s1.py`: utilidad controlada que reconstruye el archivo desde las salidas aprobadas locales.

## Regla de gobernanza

El baseline no se actualiza para hacer pasar una prueba. Cualquier modificación requiere:

1. identificar la causa del cambio;
2. demostrar que corresponde a una corrección metodológica, normativa o de insumo aprobada;
3. documentar el impacto por período;
4. aprobar el cambio mediante Pull Request;
5. registrar la decisión en el historial del repositorio.

## Tolerancias iniciales

- Energía equivalente: `1e-6 MWh`.
- DVC: `0,01 US$`.
- Precio de energía indexado: `1e-9 US$/MWh`.
- Horas e intervalos: tolerancia cero.

## Alcance

El baseline preserva la metodología productiva de `v0.3.1` y no contiene ni valida la metodología horaria histórica `v0.1.0`.

> “Validado” en este contexto significa aceptado como referencia técnica interna de regresión. No implica aprobación regulatoria ni pronunciamiento de la CNE.

## Ejecución en CI

El repositorio no versiona los insumos mensuales voluminosos ni los outputs históricos completos.
La CI recalcula precio y calendario, concilia los resultados mensuales/semestrales aprobados,
verifica los binarios disponibles y congela la deriva textual registrada. La reproducción integral
del DVC enero-junio desde insumos oficiales se ejecuta en UAT/release, no en runners hospedados.

La deriva registrada no equivale a aprobación de los cambios de contenido. Los tres casos
clasificados como `content_drift_requires_governance_review` deben resolverse mediante una revisión
técnica separada; el baseline histórico no se reescribe para ocultarlos.
