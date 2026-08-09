# Rendimiento y comparación reproducible

## Alcance

El rendimiento de `ma-dvc` se gobierna mediante mediciones reproducibles y
paridad económica. Una optimización solo es aceptable cuando conserva los
resultados contractuales dentro de las tolerancias gobernadas por el baseline
aprobado y mejora o mantiene el desempeño
observado bajo una carga equivalente.

El protocolo es independiente de una licitación concreta. El período y el
contrato son parámetros del experimento. La carga oficial inicial utiliza
`licitacion_2025_02` y junio de 2026, pero el mismo mecanismo debe poder
ejecutarse con una configuración futura, por ejemplo `licitacion_2026_01`,
sin introducir barras, zonas, adjudicatarios, bloques ni reglas codificadas en
los algoritmos.

## Protocolo formal

La comparación formal `v0.3.1`/candidato `v0.4` se ejecuta en el mismo notebook corporativo, con:

- Windows y Python 3.12;
- el mismo conjunto inmutable de insumos;
- el mismo período y contrato;
- tres ejecuciones `cold` y tres ejecuciones `warm` por escenario;
- una ejecución de calentamiento no medida antes de la serie `warm`;
- salidas separadas para evitar reutilización accidental;
- mediana, rango, desviación absoluta mediana y dispersión;
- tiempo total, tiempo del núcleo y etapas críticas;
- throughput en filas por segundo cuando el workload lo expone;
- memoria RSS máxima del proceso;
- comparación económica del DVC contra el baseline aprobado y su tolerancia
  versionada.

Una ejecución `cold` exige reiniciar Windows antes de medir y no ejecutar
previamente el workload. Una ejecución `warm` se realiza después de una
ejecución de calentamiento no medida, sin reiniciar el equipo. No se simula la
limpieza del caché del sistema operativo mediante comandos no verificables.

La especificación versionada está en:

```text
benchmarks/formal/v031_v04_202606.toml
```

La evidencia completa se genera bajo `_benchmarks/`, que está excluido de Git
porque contiene rutas locales, logs, información del equipo y resultados
operacionales.

## Criterios de aceptación

La comparación solo queda aprobada cuando se cumplen simultáneamente:

```text
mediana(core_workflow_v0.4) / mediana(total_v0.3.1) <= 1,0
mediana(immutable_total_v0.4) / mediana(total_v0.3.1) <= 1,0
mediana(etapa_crítica_v0.4) / mediana(etapa_crítica_v0.3.1) <= 1,0
|DVC total v0.4 - DVC total aprobado| <= tolerancia DVC gobernada
```

Las razones se evalúan por separado para `cold` y `warm`. No se acepta una
regresión crítica aunque la media global parezca favorable.

Los benchmarks sintéticos de CI son alarmas tempranas no autoritativas. La
decisión formal corresponde únicamente a la ejecución controlada en el
notebook corporativo.

Las comparaciones críticas formales utilizan etapas de negocio presentes en ambas
arquitecturas sobre los mismos datos reales: retiros asignados, energía en punto de
compra y DVC. Los microbenchmarks sintéticos de CI continúan siendo controles
preventivos, pero no se usan para afirmar que una implementación interna de `v0.3.1`
es equivalente a una función refactorizada de `v0.4`.


## Medición y evidencia

Las herramientas se ejecutan como módulos:

```text
python -m tools.performance.environment
python -m tools.performance.manifest
python -m tools.performance.measure_process
python -m tools.performance.dvc_parity
python -m tools.performance.formal_report
```

Cada medición conserva el comando exacto, directorio de trabajo, tiempos,
código de salida, logs y memoria RSS máxima del árbol de procesos. Los insumos
operacionales compartidos y respaldos DVC se inventariarán mediante SHA-256.

## Política de optimización

No se incorpora Polars, Parquet, DuckDB ni otra tecnología por preferencia
estética. Una modificación de rendimiento debe:

1. estar respaldada por un perfil o benchmark que identifique el cuello real;
2. permanecer parametrizada por contrato y licitación;
3. preservar streaming cuando evita materializaciones innecesarias;
4. conservar paridad económica dentro de la tolerancia gobernada por el baseline
   aprobado;
5. reducir o mantener los tiempos formales;
6. disponer de regresión automatizada;
7. simplificar o, como mínimo, no degradar la mantenibilidad.

Si la comparación formal ya cumple las puertas, no se modifica el motor solo
para producir un commit de optimización.

## Igualdad del contexto de ejecución

La comparación solo es válida cuando ambas versiones ejecutan en el mismo notebook,
con el mismo Python 3.12, el mismo período y los mismos insumos operacionales
mensuales. Los insumos `data/raw/YYYYMM` e `inputs/monthly/YYYYMM` se copian desde
una única fuente y se verifican por SHA-256.

`v0.3.1` y `v0.4` no comparten la misma representación de configuración: la
configuración tipada, los datasets de referencia y el lockfile fueron introducidos
durante la industrialización de `v0.4`. Por eso no se exige igualdad binaria entre
sus directorios `config/`. Cada release ejecuta su configuración versionada y la
equivalencia económica se demuestra mediante la paridad DVC contra el
respaldo aprobado, aplicando la tolerancia versionada del baseline.

La release de referencia formal es `v0.3.1`, porque constituye el cierre operacional
y baseline técnico estable de 2026S1 previo a `v0.4`. La paridad utiliza
`tests/golden/2026S1/expected_totals.json` como política gobernada. Para DVC se
aplica `tolerances.dvc_usd_abs` (actualmente `0,01 USD`) al rerun de
`v0.3.1`, al modo core de `v0.4` y a la corrida inmutable completa de `v0.4`. La
evidencia conserva además la diferencia Decimal observada, aunque sea mucho menor
que la tolerancia permitida.
