# Baselines económicos gobernados 2026S1

Este directorio contiene dos referencias complementarias de enero a junio de 2026. Ninguna se actualiza para hacer pasar una prueba.

## Referencia histórica

`expected_totals.json` preserva los resultados técnicos aprobados originalmente para proteger la evolución `v0.3.1 → v0.4.0`.

`reference_state_drift.json` conserva, sin ocultarla, la diferencia detectada entre algunas huellas históricas y los archivos textuales que terminaron versionados en la release.

La utilidad histórica `../../../tools/baseline/generar_baseline_2026s1.py` se mantiene únicamente para explicar la procedencia de esa referencia. No debe utilizarse para sobrescribirla durante la evolución `v0.5.0`.

## Baseline auténtico de la release v0.4.0

`released_v0.4.0.selection.json` fija de manera humana y explícita los seis `run_id` aceptados. La captura nunca usa `latest` ni selecciona una corrida por fecha de modificación.

`reference_state_resolution_v0.4.0.json` cierra las huellas vigentes para regresión de software: exige que el archivo versionado coincida con el snapshot inmovilizado por las seis corridas. Este cierre técnico no declara aprobación regulatoria ni sustituye evidencia institucional externa.

`released_v0.4.0.json` es generado desde las corridas seleccionadas y registra de forma compacta:

- identidad de release, corrida, validación, publicación y package;
- hashes de manifests, conjuntos de inputs/outputs y packages;
- precio indexado, energía equivalente y DVC por mes, zona y semestre;
- cobertura de horas e intervalos;
- hashes binarios y hashes canónicos de MA y DVC;
- coincidencia de las referencias vigentes entre repositorio y seis snapshots.

No contiene raw, runs, packages ni outputs voluminosos.

## Captura y comprobación

Desde la raíz del repositorio y con las seis corridas liberadas disponibles:

```bat
uv run --locked python -m tools.baseline.capture_released_v040 capture
uv run --locked python -m tools.baseline.capture_released_v040 check
```

`capture` verifica toda la cadena antes de escribir el JSON. `check` vuelve a construir la evidencia en memoria y exige igualdad byte a byte con el archivo versionado.

## Tolerancias heredadas

- Energía equivalente: `1e-6 MWh`.
- DVC: `0,01 US$`.
- Precio de energía indexado: `1e-9 US$/MWh`.
- Horas e intervalos: tolerancia cero.

Los hashes canónicos no tienen tolerancia: cualquier cambio requiere explicación y revisión.

## Regla de gobernanza

Una modificación exige:

1. identificar la causa;
2. demostrar el impacto por período y zona;
3. mantener o justificar expresamente la compatibilidad económica;
4. revisar selección, manifests, hashes y artefactos;
5. aprobar el cambio mediante Pull Request;
6. conservar la evidencia anterior en el historial Git.

“Validado” significa aceptado como referencia técnica interna de regresión. No implica pronunciamiento de la CNE.

## Perfil contractual CNE v1

`contractual_profile_v1.json` congela la estructura observada en los seis archivos mensuales de Asignación DX. Registra códigos CNE exactos, suministradores y aliases fuente, cobertura de los 27 `grupbalance` con prorrata, conteos y SHA-256 de cada archivo.

No contiene energía ni filas operacionales. Se genera y verifica con:

```cmd
uv run --locked python -m tools.validation.profile_contractual_dimensions capture
uv run --locked python -m tools.validation.profile_contractual_dimensions check
```

Una fila relevante para `2025/02` que no pueda vincularse al maestro bloquea la captura.
