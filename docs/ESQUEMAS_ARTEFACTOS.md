# Esquemas canónicos de artefactos MA/DVC

## Licitación de Suministro 2025/02

**Versión documental:** `1.0.0`
**Versión de schemas:** `2.0.0`
**Versión objetivo de la aplicación:** `v0.4.0`
**Estado:** implementado en la Fase 6 de `plan0.4`

---

## 1. Propósito

Este documento describe los cinco artefactos tabulares canónicos que conectan las etapas productivas del cálculo MA/DVC:

```text
ma_interval@2.0.0
assigned_withdrawal_interval@2.0.0
purchase_point_energy_interval@2.0.0
dvc_interval@2.0.0
dvc_hour@2.0.0
```

Los schemas constituyen contratos ejecutables. Cada fila se valida mediante modelos Pydantic estrictos antes de escribirse o consumirse. La validación cubre:

- encabezado exacto y ordenado;
- nombres y tipos;
- valores obligatorios;
- unidad declarada en el nombre;
- zona contractual;
- identidad temporal operacional;
- invariantes económicos;
- versión del schema.

---

## 2. Convenciones comunes

### 2.1 Identificación del schema

Cada CSV canónico comienza con:

```text
schema_version
artifact_type
```

Ejemplo:

```text
2.0.0;ma_interval
```

El identificador calificado se obtiene como:

```text
{artifact_type}@{schema_version}
```

Ejemplo:

```text
ma_interval@2.0.0
```

El identificador calificado se publica en los JSON Schema y manifests. No se agrega una tercera columna `schema_id`, porque repetiría la misma información y violaría la regla de no duplicación semántica.

### 2.2 Nombres

- Todos los encabezados son `snake_case`.
- No se admiten aliases dentro de salidas canónicas.
- Las unidades físicas y monetarias forman parte del nombre.
- Las zonas se serializan exclusivamente como `Z2` o `Z3`.
- Los archivos de compatibilidad histórica se generan mediante un exportador separado.

### 2.3 Números

- Los cálculos del dominio utilizan `decimal.Decimal`.
- Los CSV usan punto decimal y no usan separador de miles.
- No se redondean valores para ajustarlos al schema.
- El redondeo visual pertenece al reporte, no al artefacto técnico.

### 2.4 Calendario operacional

La clave temporal productiva es:

```text
fecha_operacional + hora_operacional + cuarto_hora
```

Su representación serializada es:

```text
intervalo_operacional = {yyyymmdd}_{hora_02d}_{cuarto_hora}
```

Los timestamps son auxiliares. No se usan como claves de cruce, deduplicación ni consolidación.

### 2.5 Campos temporales de intervalo

Los cuatro artefactos quinceminutales comparten:

| Campo | Tipo | Null | Regla |
|---|---|---:|---|
| `periodo` | `string` | no | `YYYYMM` |
| `fecha_operacional` | `date` | no | pertenece al período |
| `hora_operacional` | `integer` | no | `1..25` |
| `cuarto_hora` | `integer` | no | `1..4` |
| `hora_mes_operacional` | `integer` | no | correlativo observado desde 1 |
| `intervalo_operacional` | `string` | no | `YYYYMMDD_HH_Q` |
| `timestamp_referencia` | `string` | sí | auxiliar |
| `timestamp_referencia_ambigua` | `boolean` | no | `true` o `false` |

---

## 3. `ma_interval@2.0.0`

### 3.1 Propósito

Representa el resultado de PrecioEnergía, PCi y MAi para una zona y un intervalo operacional.

### 3.2 Clave primaria

```text
zona + intervalo_operacional
```

### 3.3 Orden exacto de columnas

```text
schema_version
artifact_type
periodo
fecha_operacional
hora_operacional
cuarto_hora
hora_mes_operacional
intervalo_operacional
timestamp_referencia
timestamp_referencia_ambigua
zona
barra_oferta
tension_oferta_kv
cmg_usd_mwh
precio_energia_indexado_usd_mwh
pci_usd_mwh
pmme_usd_mwh
limite_inferior_usd_mwh
limite_activacion_inferior_usd_mwh
limite_activacion_superior_usd_mwh
limite_superior_usd_mwh
banda_ma
mai_usd_mwh
fuente_cmg
metodologia_calculo
motor_calculo
```

### 3.4 Campos de negocio

| Campo | Tipo | Unidad | Descripción |
|---|---|---|---|
| `zona` | enum | — | `Z2` o `Z3` |
| `barra_oferta` | string | — | barra de oferta del contrato |
| `tension_oferta_kv` | integer | kV | tensión nominal |
| `cmg_usd_mwh` | decimal | US$/MWh | costo marginal del intervalo |
| `precio_energia_indexado_usd_mwh` | decimal | US$/MWh | precio mensual indexado |
| `pci_usd_mwh` | decimal | US$/MWh | precio auxiliar resultante de la banda |
| `pmme_usd_mwh` | decimal | US$/MWh | PMMe contractual |
| `limite_inferior_usd_mwh` | decimal | US$/MWh | `0,3 × PMMe` |
| `limite_activacion_inferior_usd_mwh` | decimal | US$/MWh | `0,5 × PMMe` |
| `limite_activacion_superior_usd_mwh` | decimal | US$/MWh | `1,5 × PMMe` |
| `limite_superior_usd_mwh` | decimal | US$/MWh | `1,7 × PMMe` |
| `banda_ma` | enum | — | una de las cinco bandas canónicas |
| `mai_usd_mwh` | decimal | US$/MWh | `PCi - PrecioEnergía` |
| `fuente_cmg` | string | — | fuente lógica o relativa |
| `metodologia_calculo` | string | — | metodología aplicada |
| `motor_calculo` | string | — | `python_decimal` |

### 3.5 Invariantes

```text
mai_usd_mwh
=
pci_usd_mwh - precio_energia_indexado_usd_mwh
```

Los cuatro umbrales deben ser estrictamente crecientes.

---

## 4. `assigned_withdrawal_interval@2.0.0`

### 4.1 Propósito

Representa la energía de retiro atribuible a la Licitación 2025/02 después de aplicar el factor mensual de asignación.

### 4.2 Clave primaria

```text
zona + clave + intervalo_operacional
```

### 4.3 Orden exacto de columnas

```text
schema_version
artifact_type
periodo
fecha_operacional
hora_operacional
cuarto_hora
hora_mes_operacional
intervalo_operacional
timestamp_referencia
timestamp_referencia_ambigua
zona
nombre_barra_retiro
tension_retiro_kv
clave
nombre_corto
descripcion
metodo_asignacion
factor_asignacion
energia_retiro_original_kwh
energia_asignada_kwh
fecha_medicion_origen
cuarto_hora_mes_origen
zona_balance_origen
```

### 4.4 Invariante

```text
energia_asignada_kwh
=
energia_retiro_original_kwh × factor_asignacion
```

La energía conserva el signo del balance.

---

## 5. `purchase_point_energy_interval@2.0.0`

### 5.1 Propósito

Representa la energía atribuible al contrato, referenciada y expandida hasta un punto de compra, antes de aplicar la modulación `fm/fmPO`.

### 5.2 Clave primaria

```text
zona + barra_punto_compra + intervalo_operacional
```

### 5.3 Orden exacto de columnas

```text
schema_version
artifact_type
periodo
fecha_operacional
hora_operacional
cuarto_hora
hora_mes_operacional
intervalo_operacional
timestamp_referencia
timestamp_referencia_ambigua
zona
barra_punto_compra
energia_punto_compra_kwh
source_rows_count
```

`source_rows_count` indica cuántas contribuciones de detalle se agregaron en la fila.

---

## 6. `dvc_interval@2.0.0`

### 6.1 Propósito

Representa la valorización DVC de un punto de compra en un intervalo operacional.

### 6.2 Clave primaria

```text
zona + barra_punto_compra + intervalo_operacional
```

### 6.3 Orden exacto de columnas

```text
schema_version
artifact_type
periodo
fecha_operacional
hora_operacional
cuarto_hora
hora_mes_operacional
intervalo_operacional
timestamp_referencia
timestamp_referencia_ambigua
zona
barra_punto_compra
energia_punto_compra_kwh
fm_punto_compra
fm_punto_oferta
factor_modulacion
energia_equivalente_mwh
mai_usd_mwh
dvc_usd
source_rows_count
metodologia_calculo
```

### 6.4 Invariantes

```text
factor_modulacion
=
fm_punto_compra / fm_punto_oferta
```

```text
energia_equivalente_mwh
=
energia_punto_compra_kwh × factor_modulacion / -1000
```

```text
dvc_usd
=
energia_equivalente_mwh × mai_usd_mwh
```

---

## 7. `dvc_hour@2.0.0`

### 7.1 Propósito

Representa la consolidación horaria posterior a la valorización de los intervalos de 15 minutos.

### 7.2 Clave primaria

```text
fecha_operacional + hora_operacional
```

### 7.3 Orden exacto de columnas

```text
schema_version
artifact_type
periodo
fecha_operacional
hora_operacional
hora_mes_operacional
timestamp_referencia_hora
timestamp_referencia_ambigua
intervalos_z2
intervalos_z3
energia_equivalente_z2_mwh
energia_equivalente_z3_mwh
energia_equivalente_total_mwh
dvc_z2_usd
dvc_z3_usd
dvc_total_usd
mai_equivalente_z2_usd_mwh
mai_equivalente_z3_usd_mwh
metodologia_calculo
```

### 7.4 Invariantes

```text
energia_equivalente_total_mwh
=
energia_equivalente_z2_mwh + energia_equivalente_z3_mwh
```

```text
dvc_total_usd
=
dvc_z2_usd + dvc_z3_usd
```

Si la energía de una zona es distinta de cero:

```text
mai_equivalente_zona_usd_mwh
=
dvc_zona_usd / energia_equivalente_zona_mwh
```

Si la energía es cero, el MA equivalente debe ser nulo.

---

## 8. JSON Schema

Los schemas ejecutables se encuentran en:

```text
config/schemas/artifacts/
```

Se generan exclusivamente desde los modelos Pydantic:

```bat
python tools\schemas\generate_artifact_schemas.py
```

Se verifica sincronización mediante:

```bat
python tools\schemas\generate_artifact_schemas.py --check
```

No se editan manualmente.

---

## 9. Lectura y escritura

Los artefactos canónicos se escriben mediante:

```text
infrastructure/artifact_io.py
```

La lectura exige:

1. existencia del archivo;
2. encabezado exactamente igual al schema;
3. mismo orden de columnas;
4. ausencia de columnas adicionales;
5. validación de todas las filas.

Las salidas se escriben atómicamente. Un error impide publicar un archivo parcial.

---

## 10. Compatibilidad con `v0.3`

La salida productiva principal es siempre `v2`.

Cuando un consumidor existente requiera el layout histórico:

```bat
ma-dvc export 2026-06 --schema v0.3
```

La exportación se escribe por defecto en:

```text
exports/v0.3/202606/
```

Reglas:

- el exportador lee exclusivamente artefactos canónicos válidos;
- el exportador no recalcula MA ni DVC;
- la compatibilidad es un cambio de representación, no de metodología;
- la salida histórica no debe alimentar etapas productivas nuevas;
- `exports/` no se versiona;
- el campo histórico `precio_contrato_usd_mwh` recibe `pci_usd_mwh` para reproducir el layout anterior, quedando esa equivalencia documentada.

---

## 11. Política de evolución

- Un cambio compatible puede incrementar versión menor.
- Eliminar, renombrar, reordenar o cambiar el significado de una columna requiere versión mayor.
- Agregar una columna obligatoria requiere una nueva versión de schema.
- La versión de la aplicación y la versión del schema evolucionan de forma independiente.
- Los manifests deben registrar el identificador calificado de cada artefacto.

---

## 12. Criterio de aceptación

Un artefacto se considera canónico solo si:

```text
[ ] declara schema_version 2.0.0
[ ] declara artifact_type correcto
[ ] tiene encabezado exacto
[ ] usa snake_case
[ ] usa Z2/Z3
[ ] incluye unidades en nombres cuantitativos
[ ] usa intervalo_operacional como clave temporal
[ ] trata timestamps como auxiliares
[ ] no contiene aliases duplicados
[ ] cumple invariantes Pydantic
[ ] fue escrito mediante escritura atómica
```
