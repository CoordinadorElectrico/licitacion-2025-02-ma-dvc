# Configuración contractual y referencias oficiales

## 1. Propósito

Este documento describe la configuración canónica utilizada por `v0.4.0` para representar la Licitación de Suministro 2025/02 y seleccionar sus referencias oficiales.

La regla de diseño es:

```text
un parámetro contractual crítico → una única fuente tipada y versionada
```

Los scripts productivos no deben declarar por cuenta propia precios base, PMMe, multiplicadores de bandas, puntos de oferta, ventanas CPI ni factores de modulación.

## 2. Archivos canónicos

```text
config/contracts/licitacion_2025_02.toml
config/calendar/exceptions.toml
config/references/cpi.toml
config/references/modulation.toml
config/schemas/

inputs/reference/cpi/cpi_cne.csv
inputs/reference/modulation/modulacion_energia__ds_20t_2025.csv
inputs/reference/modulation/modulacion_energia__ds_4t_2026.csv
```

## 3. Contrato

`config/contracts/licitacion_2025_02.toml` contiene:

- identificación del contrato y suministrador;
- vigencia del suministro;
- precio base adjudicado;
- coeficientes de indexación;
- ventana y rezago CPI;
- PMMe y multiplicadores del MA;
- puntos de oferta Z2 y Z3;
- rutas de referencias;
- antecedentes normativos.

Los umbrales MA se derivan durante la carga:

```text
0,3 × PMMe
0,5 × PMMe
1,5 × PMMe
1,7 × PMMe
```

No se registran como constantes independientes.

## 4. Calendario operacional

`config/calendar/exceptions.toml` declara:

- zona horaria documental;
- granularidad;
- cobertura;
- perfil estándar de 24 horas;
- excepciones de hora adicional o faltante.

Los perfiles mensuales se derivan automáticamente. No se enumeran manualmente los meses normales.

## 5. CPI

`config/references/cpi.toml` identifica el dataset, su serie, ruta y SHA-256.

`inputs/reference/cpi/cpi_cne.csv` registra una fila por mes:

```text
month
value
source
source_document
downloaded_on
is_substitution
notes
```

La actualización de CPI requiere:

1. incorporar una nueva fila trazable;
2. no modificar meses históricos sin antecedente formal;
3. recalcular el SHA-256 del CSV;
4. actualizar `config/references/cpi.toml`;
5. ejecutar `ma-dvc config check`;
6. versionar dataset y registro en el mismo commit.

No se incorporan filas futuras vacías. La ausencia de un mes se representa por ausencia de observación y se reporta como período aún no calculable.

## 6. Modulación por vigencia

`config/references/modulation.toml` registra las tablas de factores oficiales mediante:

```text
dataset_id
effective_from
effective_to
published_on
source_document
path
sha256
expected_record_count
```

Para un período mensual, la aplicación selecciona la única tabla cuya vigencia contiene el primer día del mes.

La operación mensual ya no requiere copiar la misma tabla a `inputs/monthly/YYYYMM/dvc/modulacion/`.

Para incorporar una nueva fijación:

1. crear un CSV canónico en `inputs/reference/modulation/`;
2. cerrar, si corresponde, la vigencia del dataset anterior;
3. registrar el nuevo dataset y su vigencia;
4. calcular y registrar su SHA-256;
5. validar ausencia de solapamientos;
6. ejecutar `ma-dvc config check`;
7. versionar todos los cambios juntos.

## 7. Integridad

Los datasets de referencia se rechazan si:

- no existen;
- el SHA-256 no coincide;
- tienen encabezados o valores inválidos;
- contienen meses o barras duplicados;
- no cumplen el número esperado de registros;
- una vigencia se superpone con otra;
- no existe una única referencia aplicable al período;
- falta el punto de oferta de Z2 o Z3.

## 8. Validación

Comando principal:

```bat
ma-dvc config check
```

Salida JSON:

```bat
ma-dvc config check --json
```

La validación informa:

- coeficientes;
- umbrales derivados;
- cobertura CPI base;
- meses de precio calculables;
- cobertura del calendario;
- selección de modulación por mes;
- puntos de oferta;
- hashes de configuración y referencias.

Estados:

```text
PASS     configuración íntegra y completa para el alcance evaluado
WARNING  configuración válida con referencias futuras aún pendientes
FAIL     error que impide utilizar la configuración
```

## 9. JSON Schema

Los schemas de `config/schemas/` se generan desde los modelos Pydantic:

```bat
python tools\config\generate_schemas.py
```

No deben editarse manualmente. Si cambia un modelo, se regeneran y se revisa el diff.

## 10. Compatibilidad

`config/calendario_operacional.json` deja de ser fuente productiva y se elimina del repositorio.

Los archivos mensuales históricos de modulación pueden conservarse fuera del paquete productivo como antecedentes de ejecuciones anteriores, pero `v0.4.0` no los utiliza para una corrida nueva.
