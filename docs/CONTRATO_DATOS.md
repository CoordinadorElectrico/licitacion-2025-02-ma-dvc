# Contrato de datos canónico

## Licitación de Suministro 2025/02 — MA y DVC

**Identificador:** `DATA-MA-DVC-2025-02`
**Versión documental:** `1.1.0`
**Versión objetivo del software:** `v0.4.0`
**Estado:** implementado para los artefactos productivos de la Fase 6
**Responsable técnico principal:** Álvaro Arteaga

---

## 1. Propósito

Este documento define los contratos de datos de entrada, transformación y salida del sistema MA/DVC de la Licitación 2025/02.

Su objetivo es asegurar que:

- cada campo tenga un significado único;
- las unidades y signos sean explícitos;
- las claves primarias estén formalmente definidas;
- los artefactos sean validables antes de procesarse;
- los cambios de esquema sean versionados;
- terceros puedan replicar el flujo sin depender de conocimiento tácito;
- la refactorización `v0.4.0` preserve los resultados económicos aceptados.

Este documento describe el esquema canónico objetivo. Las salidas actuales de `v0.3.1` se mantendrán únicamente mediante una capa de compatibilidad controlada cuando sea necesario.

---

## 2. Principios del contrato de datos

1. **Semántica inequívoca:** un nombre representa un único concepto.
2. **Unidad en el nombre:** todo valor físico o monetario declara su unidad.
3. **Signo explícito:** los campos energéticos documentan su convención.
4. **Claves estables:** los cruces no dependen de posiciones de filas ni timestamps ambiguos.
5. **Schema versionado:** cada fila declara `artifact_type` y `schema_version`; el identificador calificado se registra como `{artifact_type}@{schema_version}` en schemas y manifests.
6. **Lineage:** cada salida registra archivo, hash y fila de origen cuando corresponde.
7. **Null controlado:** los nulos solo se permiten donde el contrato los autoriza.
8. **No duplicación semántica:** no coexistirán dos columnas con el mismo significado.
9. **Compatibilidad explícita:** cualquier alias histórico estará documentado y tendrá fecha de retiro.
10. **Validación previa:** ningún artefacto se utiliza antes de validar su contrato.

---

## 3. Convenciones generales

### 3.1 Formato tabular

| Propiedad | Convención canónica |
|---|---|
| Formato externo principal | CSV delimitado por `;` |
| Codificación de salida | UTF-8 |
| Codificación de entrada admitida | UTF-8 o UTF-8 con BOM |
| Separador decimal de salida | punto `.` |
| Separador de miles | no se utiliza |
| Encabezados | `snake_case`, ASCII cuando sea posible |
| Fin de línea | `LF` para artefactos canónicos; lectura tolerante a `CRLF` |
| Null en CSV | campo vacío |
| Booleanos | `true` / `false` en JSON; `SI` / `NO` solo en exportaciones humanas |
| Fechas | `YYYY-MM-DD` |
| Mes | `YYYYMM` |
| Datetime de auditoría | ISO 8601 con zona cuando corresponda |

### 3.2 Tipos lógicos

| Tipo | Definición |
|---|---|
| `string` | texto Unicode normalizado |
| `code` | identificador estable, sin espacios significativos |
| `integer` | entero base 10 |
| `decimal` | número decimal, serializado con punto |
| `date` | fecha ISO `YYYY-MM-DD` |
| `datetime` | fecha/hora ISO 8601 |
| `boolean` | verdadero/falso |
| `enum` | valor perteneciente a un conjunto cerrado |
| `sha256` | 64 caracteres hexadecimales en minúsculas |

### 3.3 Zonas

Los únicos valores canónicos son:

```text
Z2
Z3
```

No se aceptan `z2`, `Zona 2`, `2` ni otras variantes dentro de artefactos canónicos. Los adaptadores de entrada pueden normalizarlas.

### 3.4 Barras

Las barras se normalizan para cruce mediante una clave interna, pero se conserva además el nombre oficial de presentación.

Campos recomendados:

```text
barra_codigo
barra_nombre
barra_tension_kv
```

No se debe usar una concatenación visual como única identidad si existe un identificador oficial más estable.

---

## 4. Campos comunes de trazabilidad

Todo artefacto tabular productivo incluye al comienzo de cada fila:

| Campo | Tipo | Obligatorio | Descripción |
|---|---|---:|---|
| `schema_version` | `string` | sí | versión semántica del schema |
| `artifact_type` | `code` | sí | tipo estable de artefacto |
| `periodo` | `code` | sí | mes `YYYYMM`, salvo artefactos sin dimensión mensual |

El identificador calificado se construye como:

```text
{artifact_type}@{schema_version}
```

La aplicación no repite una columna adicional `schema_id`, porque sería semánticamente redundante. Los JSON Schema y manifests sí registran el identificador calificado.

Los metadatos de corrida se registran en el manifest, no se repiten en millones de filas:

| Campo de manifest | Tipo | Descripción |
|---|---|---|
| `run_id` | `code` | identificador inmutable de la corrida, desde la Fase 9 |
| `created_at_utc` | `datetime` | fecha de creación |
| `app_version` | `string` | versión de la aplicación |
| `git_commit` | `string` | commit de origen |
| `config_sha256` | `sha256` | hash de configuración efectiva |
| `input_sha256` | `sha256` | hash del archivo fuente |
| `output_sha256` | `sha256` | hash del artefacto generado |

Las rutas publicadas deben ser relativas o lógicas. No deben contener rutas personales como `C:\Trabajo\...`.

---

## 5. Contrato temporal común

### 5.1 Intervalo operacional

| Campo | Tipo | Null | Regla |
|---|---|---:|---|
| `fecha_operacional` | `date` | no | fecha operacional del registro |
| `hora_operacional` | `integer` | no | `1..25`, validado por calendario |
| `cuarto_hora` | `integer` | no | `1..4` |
| `intervalo_operacional` | `code` | no | `{yyyymmdd}_{hh}_{q}` |
| `hora_mes_operacional` | `integer` | no | correlativo observado, `1..N` |
| `timestamp_referencia` | `datetime` | sí | auxiliar, no clave |
| `timestamp_referencia_ambigua` | `boolean` | no | indica ambigüedad o imposibilidad de representar timestamp civil |

Patrón de `intervalo_operacional`:

```regex
^\d{8}_(0[1-9]|1\d|2[0-5])_[1-4]$
```

Clave primaria temporal:

```text
fecha_operacional + hora_operacional + cuarto_hora
```

El campo `intervalo_operacional` es su representación serializada.

### 5.2 Hora operacional

La clave horaria es:

```text
fecha_operacional + hora_operacional
```

No se utiliza `hora_mes_operacional` como clave primaria, porque es un correlativo derivado.

---

## 6. Entrada `cmg_source@1.0.0`

### 6.1 Propósito

Representa los costos marginales quinceminutales recibidos para el período.

### 6.2 Campos mínimos de entrada

| Campo fuente esperado | Tipo lógico | Obligatorio | Normalización |
|---|---|---:|---|
| `nombre_barra` | `string` | sí | trim y homologación |
| `tension` | `decimal` | sí | se normaliza a kV entero cuando aplica |
| `FECHA` | `string/date` | sí | se normaliza a `fecha_operacional` |
| `HORA` | `integer` | sí | convención de fuente documentada |
| `MINUTO` | `integer` | sí | `0`, `15`, `30`, `45` |
| `CMg[USD/MWh]` | `decimal` | sí | `cmg_usd_mwh` |
| `Cuarto de Hora` | `integer` | sí | índice mensual o cuarto según fuente; debe detectarse y documentarse |

### 6.3 Reglas

- debe existir cobertura completa para Alto Jahuel 220 kV y Charrúa 220 kV;
- cada zona debe tener un único CMg por intervalo operacional;
- no se aceptan CMg nulos, no finitos ni no numéricos;
- el período de todas las filas debe coincidir con el solicitado;
- los duplicados son error crítico.

---

## 7. Salida `ma_interval@2.0.0`

La implementación ejecutable corresponde a `MAIntervalV2`.

Clave primaria:

```text
zona + intervalo_operacional
```

Campos canónicos, en orden:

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

Invariantes:

```text
mai_usd_mwh = pci_usd_mwh - precio_energia_indexado_usd_mwh
```

Los cuatro umbrales deben ser estrictamente crecientes y la zona solo puede ser `Z2` o `Z3`.

## 8. Entrada `balance_withdrawal_source@1.0.0`

Campos mínimos utilizados:

| Campo fuente | Tipo | Obligatorio | Uso |
|---|---|---:|---|
| `nombre_barra` | `string` | sí | barra de retiro |
| `tension` | `decimal` | sí | tensión de retiro |
| `clave` | `string` | sí | identificación del retiro |
| `Cuarto de Hora` | `integer` | sí | orden temporal operacional |
| `Fecha_Medicion` | `datetime` | sí | referencia temporal fuente |
| `descripcion` | `string` | sí | descripción/empresa |
| `medida_3` | `decimal` | sí | energía de retiro con signo |
| `Zona` | `string` | sí | zona de origen del balance |
| `Nombre_Corto` | `string` | sí | propietario o grupo balance |
| `tipo` | `string` | sí | filtro de retiro |

Reglas:

- `medida_3` se interpreta en kWh por intervalo;
- el retiro esperado mantiene signo negativo;
- el archivo puede contener columnas adicionales, que no cambian la semántica de las utilizadas;
- el adaptador debe registrar el nombre de la columna fuente y no inferir silenciosamente otra medida.

---

## 9. Salida `withdrawal_interval@2.0.0`

Clave primaria de trazabilidad:

```text
clave_retiro + intervalo_operacional + source_file + source_row_number
```

Campos principales:

| Campo | Tipo | Null | Unidad | Descripción |
|---|---|---:|---|---|
| campos comunes y temporales | — | no | — | trazabilidad |
| `barra_retiro_nombre` | `string` | no | — | barra del balance |
| `barra_retiro_tension_kv` | `decimal` | no | kV | tensión |
| `clave_retiro` | `string` | no | — | clave de retiro |
| `propietario_nombre_corto` | `string` | no | — | propietario fuente |
| `zona_balance` | `string` | no | — | Norte/Sur distribución |
| `energia_retiro_kwh` | `decimal` | no | kWh | valor de `medida_3` |
| `signo_esperado` | `enum` | no | — | `RETIRO_NEGATIVO` |

---

## 10. Entrada `allocation_dx_source@1.0.0`

Campos obligatorios:

```text
grupbalance
suministrador
codigo_cne
energia_kwh
```

Reglas:

- archivo definitivo del mes;
- energías numéricas;
- proveedor y código se normalizan para cruce;
- todas las filas del universo mensual se consideran en el denominador según la regla de negocio;
- las filas objetivo se identifican por suministrador y prefijo contractual.

---

## 11. Salida `allocation_factor@1.0.0`

Clave primaria:

```text
periodo + propietario_nombre_corto
```

| Campo | Tipo | Null | Unidad | Descripción |
|---|---|---:|---|---|
| `periodo` | `code` | no | — | mes |
| `propietario_nombre_corto` | `string` | no | — | propietario/grupo balance |
| `zona` | `enum` | no | — | Z2/Z3 |
| `metodo_asignacion` | `enum` | no | — | `DIRECTO` o `ASIGNACION_DX` |
| `energia_total_dx_kwh` | `decimal` | sí | kWh | denominador; nulo para directo |
| `energia_contrato_dx_kwh` | `decimal` | sí | kWh | numerador; nulo para directo |
| `factor_asignacion` | `decimal` | no | adimensional | 1 o numerador/denominador |
| `estado` | `enum` | no | — | `OK`, `DIRECTO_100`, u otro código controlado |

---

## 12. Salida `assigned_withdrawal_interval@2.0.0`

La implementación ejecutable corresponde a `RetiroAsignadoIntervalV2`.

Clave primaria de negocio:

```text
zona + clave + intervalo_operacional
```

Campos canónicos, en orden:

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

Invariante:

```text
energia_asignada_kwh
=
energia_retiro_original_kwh × factor_asignacion
```

La energía conserva el signo de la fuente de balance.

## 13. Salida `reference_factor@1.0.0`

Clave primaria:

```text
semestre + barra_retiro_fr + barra_punto_compra
```

| Campo | Tipo | Null | Unidad |
|---|---|---:|---|
| `semestre` | `code` | no | — |
| `barra_retiro_fr` | `string` | no | — |
| `sistema` | `string` | no | — |
| `barra_punto_compra` | `string` | no | — |
| `factor_referenciacion` | `decimal` | no | adimensional |
| `prioridad_hoja_fuente` | `integer` | sí | — |

La suma por `barra_retiro_fr` debe ser 1 dentro de tolerancia, salvo que una regla de ajuste documentada aplique posteriormente.

---

## 14. Salida `loss_factor_month@1.0.0`

Clave primaria:

```text
periodo + sistema
```

| Campo | Tipo | Null | Unidad |
|---|---|---:|---|
| `periodo` | `code` | no | — |
| `sistema` | `string` | no | — |
| `factor_perdidas` | `decimal` | no | adimensional |
| `source_file` | `string` | no | — |
| `source_sha256` | `sha256` | no | — |

---

## 15. Entrada `modulation_factor@1.0.0`

Clave primaria:

```text
vigencia + barra_punto_compra
```

| Campo | Tipo | Null | Unidad | Descripción |
|---|---|---:|---|---|
| `vigencia_desde` | `date` | no | — | inicio de vigencia |
| `vigencia_hasta` | `date` | sí | — | fin exclusivo o abierto |
| `barra_punto_compra` | `string` | no | — | barra oficial |
| `fm_energia` | `decimal` | no | adimensional | factor de modulación de energía |
| `acto_fuente` | `string` | no | — | decreto/resolución |
| `source_sha256` | `sha256` | no | — | hash fuente |

En `v0.4.0` la selección debe realizarse por vigencia; no se debe copiar manualmente el mismo archivo a cada mes cuando la fuente es idéntica.

---

## 16. Salida `purchase_point_energy_interval@2.0.0`

La implementación ejecutable corresponde a `EnergiaPuntoCompraIntervalV2`.

Clave primaria:

```text
zona + barra_punto_compra + intervalo_operacional
```

Campos canónicos, en orden:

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

`energia_punto_compra_kwh` mantiene el signo del balance y aún no incorpora el factor de modulación `fm/fmPO`.

## 17. Salida `dvc_interval@2.0.0`

La implementación ejecutable corresponde a `DVCIntervalV2`.

Clave primaria:

```text
zona + barra_punto_compra + intervalo_operacional
```

Campos canónicos, en orden:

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

Invariantes:

```text
factor_modulacion = fm_punto_compra / fm_punto_oferta
energia_equivalente_mwh = energia_punto_compra_kwh × factor_modulacion / -1000
dvc_usd = energia_equivalente_mwh × mai_usd_mwh
```

## 18. Salida `dvc_hour@2.0.0`

La implementación ejecutable corresponde a `DVCHourV2`.

Clave primaria:

```text
fecha_operacional + hora_operacional
```

Campos canónicos, en orden:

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

Invariantes:

```text
energia_equivalente_total_mwh = energia_equivalente_z2_mwh + energia_equivalente_z3_mwh
dvc_total_usd = dvc_z2_usd + dvc_z3_usd
```

Cuando la energía de una zona es distinta de cero:

```text
mai_equivalente_zona_usd_mwh = dvc_zona_usd / energia_equivalente_zona_mwh
```

Cuando la energía es cero, el MA equivalente debe ser nulo.

## 19. Salida `dvc_month@1.0.0`

Clave primaria:

```text
periodo
```

Campos mínimos:

```text
periodo
horas_operacionales
intervalos_z2
intervalos_z3
energia_equivalente_z2_mwh
energia_equivalente_z3_mwh
energia_equivalente_total_mwh
dvc_z2_usd
dvc_z3_usd
dvc_total_usd
estado_validacion
run_id
```

Debe incluir además la distribución de días de 23, 24 o 25 horas y los controles de conciliación.

---

## 20. Manifest `run_manifest@1.0.0`

Campos mínimos:

```text
schema_id
schema_version
run_id
periodo
status
started_at_utc
finished_at_utc
duration_seconds
app_version
git_commit
git_dirty
operator
host
python_version
config_files[]
input_artifacts[]
output_artifacts[]
validations[]
metrics
warnings[]
errors[]
```

Cada artefacto debe registrar:

```text
logical_name
relative_path
sha256
size_bytes
schema_id
schema_version
row_count
```

---

## 21. Mapeo de compatibilidad desde `v0.3.1`

| Campo `v0.3.1` | Campo canónico `v0.4.0` | Acción |
|---|---|---|
| `precio_contrato_usd_mwh` en MAi | `pci_usd_mwh` | cambio semántico obligatorio |
| inexistente | `precio_energia_indexado_usd_mwh` | campo nuevo obligatorio |

### Estado de implementación desde la Fase 6

Los cinco artefactos productivos implementan schemas canónicos ejecutables mediante Pydantic y JSON Schema. El detalle exacto se publica en `docs/ESQUEMAS_ARTEFACTOS.md`.

Las salidas MA nuevas cumplen el esquema canónico:

- publican `precio_energia_indexado_usd_mwh`;
- publican `pci_usd_mwh`;
- no escriben `precio_contrato_usd_mwh`;
- identifican `motor_calculo = python_decimal`;
- utilizan el límite superior derivado `146,3224 US$/MWh`.

Los lectores conservan temporalmente compatibilidad de entrada con el campo histórico, exclusivamente para abrir artefactos de `v0.3.1`.
| `Barra_Pto_Compra` | `barra_punto_compra` | eliminar duplicación |
| `barra_pto_compra` | `barra_punto_compra` | renombrar |
| `medida_3` en retiros asignados | `energia_retiro_asignada_kwh` | renombrar según semántica |
| `medida_3_original` | `energia_retiro_original_kwh` | renombrar |
| `factor_licitacion_2025_02` | `factor_asignacion` | renombrar |
| `energia_eq_mwh` | `energia_equivalente_mwh` | expandir nombre |
| `mai_eq_z2_usd_mwh` | `ma_equivalente_z2_usd_mwh` | expandir nombre |
| `fecha`, `hora` | campos de exportación de compatibilidad | no canónicos |
| `timestamp_intervalo` | `timestamp_referencia` | auxiliar, no clave |
| `metodologia_calculo` por fila | manifest de corrida | retirar de cada fila cuando sea redundante |

La compatibilidad se implementa como exportación explícita:

```bat
ma-dvc export 2026-06 --schema v0.3
```

El exportador transforma representación, no recalcula resultados ni habilita una metodología alternativa. No se mantendrán aliases indefinidamente en el esquema canónico.

---

## 22. Versionado de schemas

Se utilizará versionado semántico:

- **major:** cambio incompatible de nombre, tipo, unidad, clave o significado;
- **minor:** campo opcional nuevo o ampliación compatible;
- **patch:** corrección documental sin cambio del contrato.

Todo archivo canónico debe declarar versión de esquema. La versión de la aplicación y la versión del esquema son independientes.

---

## 23. Validación y rechazo

Un adaptador debe rechazar un archivo cuando:

- falta una columna obligatoria;
- una clave primaria está vacía;
- existe un duplicado no permitido;
- una fecha no pertenece al período;
- un número obligatorio no es finito;
- una unidad no coincide con el contrato;
- una enumeración contiene un valor desconocido;
- una relación de integridad falla;
- el hash esperado no coincide.

La normalización de encabezados, tildes o BOM puede realizarse únicamente en la capa de entrada y debe registrarse como acción de adaptación.

---

## 24. Seguridad y confidencialidad

Los contratos no autorizan por sí solos la publicación de los datos.

Los paquetes externos deben:

- omitir rutas locales;
- excluir credenciales y archivos temporales;
- separar dentro del único paquete oficial el código soportado, el manifest de insumos y los resultados;
- registrar hashes;
- incluir únicamente los campos necesarios;
- respetar las políticas institucionales de información.

---

## 25. Criterio de implementación

La Fase 6 de `plan0.4` implementa estos schemas mediante modelos tipados, validadores, JSON Schema, pruebas de frontera y exportación de compatibilidad explícita.

Un artefacto se considera conforme cuando:

- valida contra su modelo;
- cumple su clave primaria;
- satisface sus invariantes;
- registra versión y lineage;
- puede ser leído por un tercero sin consultar el código fuente.
