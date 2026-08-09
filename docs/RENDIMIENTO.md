# Rendimiento y comparación reproducible

## Alcance

El rendimiento de `ma-dvc` se gobierna mediante mediciones reproducibles y
paridad económica. Una optimización solo es aceptable cuando conserva
exactamente los resultados contractuales y mejora o mantiene el desempeño
observado bajo una carga equivalente.

El protocolo es independiente de una licitación concreta. El período y el
contrato son parámetros del experimento. La carga oficial inicial utiliza
`licitacion_2025_02` y junio de 2026, pero el mismo mecanismo debe poder
ejecutarse con una configuración futura, por ejemplo `licitacion_2026_01`,
sin introducir barras, zonas, adjudicatarios, bloques ni reglas codificadas en
los algoritmos.

## Protocolo formal

La comparación v0.3/v0.4 se ejecuta en el mismo notebook corporativo, con:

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
- comparación económica exacta del DVC.

Una ejecución `cold` exige reiniciar Windows antes de medir y no ejecutar
previamente el workload. Una ejecución `warm` se realiza después de una
ejecución de calentamiento no medida, sin reiniciar el equipo. No se simula la
limpieza del caché del sistema operativo mediante comandos no verificables.

La especificación versionada está en:

```text
benchmarks/formal/v03_v04_202606.toml
```

La evidencia completa se genera bajo `_benchmarks/`, que está excluido de Git
porque contiene rutas locales, logs, información del equipo y resultados
operacionales.

## Criterios de aceptación

La comparación solo queda aprobada cuando se cumplen simultáneamente:

```text
mediana(core_workflow_v0.4) / mediana(total_v0.3) <= 1,0
mediana(immutable_total_v0.4) / mediana(total_v0.3) <= 1,0
mediana(etapa_crítica_v0.4) / mediana(etapa_crítica_v0.3) <= 1,0
DVC total v0.4 - DVC total v0.3 = 0 USD
```

Las razones se evalúan por separado para `cold` y `warm`. No se acepta una
regresión crítica aunque la media global parezca favorable.

Los benchmarks sintéticos de CI son alarmas tempranas no autoritativas. La
decisión formal corresponde únicamente a la ejecución controlada en el
notebook corporativo.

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
código de salida, logs y memoria RSS máxima. Los insumos y respaldos DVC se
inventarían mediante SHA-256.

## Política de optimización

No se incorpora Polars, Parquet, DuckDB ni otra tecnología por preferencia
estética. Una modificación de rendimiento debe:

1. estar respaldada por un perfil o benchmark que identifique el cuello real;
2. permanecer parametrizada por contrato y licitación;
3. preservar streaming cuando evita materializaciones innecesarias;
4. conservar paridad económica exacta;
5. reducir o mantener los tiempos formales;
6. disponer de regresión automatizada;
7. simplificar o, como mínimo, no degradar la mantenibilidad.

Si la comparación formal ya cumple las puertas, no se modifica el motor solo
para producir un commit de optimización.

## Igualdad del contexto de ejecución

La comparación entre versiones solo es válida cuando ambas ejecutan el mismo período,
contrato, insumos y configuración contractual. Antes de medir se deben generar y
comparar manifests SHA-256 de `inputs/` y `config/`; cualquier diferencia invalida
la serie completa. Las representaciones internas propias de cada versión pueden
diferir, pero no los parámetros económicos, calendarios, factores ni datasets
utilizados por el cálculo.

La paridad económica formal exige diferencia Decimal igual a cero entre el respaldo aprobado, el rerun de `v0.3.0`, el modo core de `v0.4` y la corrida inmutable completa de `v0.4`.
