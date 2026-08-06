# Contrato de datos canónico

## Licitación de Suministro 2025/02 — MA y DVC

**Identificador:** `DATA-MA-DVC-2025-02`
**Versión documental:** `1.0.0`
**Versión objetivo del software:** `v0.4.0`
**Estado:** aprobado para implementación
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
5. **Schema versionado:** cada artefacto declara `schema_id` y `schema_version`.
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

Todo artefacto canónico producido por una corrida debe incluir, directamente o en su manifest:

| Campo | Tipo | Obligatorio | Descripción |
|---|---|---:|---|
| `schema_id` | `code` | sí | identificador del esquema |
| `schema_version` | `string` | sí | versión semántica del esquema |
| `run_id` | `code` | sí | identificador inmutable de la corrida |
| `periodo` | `code` | sí | mes `YYYYMM` |
| `created_at_utc` | `datetime` | en manifest | fecha de creación |
| `app_version` | `string` | en manifest | versión de la aplicación |
| `git_commit` | `string` | en manifest | commit de origen |
| `config_sha256` | `sha256` | en manifest | hash de configuración efectiva |
| `input_sha256` | `sha256` | en lineage | hash del archivo fuente |
| `source_file` | `string` | cuando aplica | ruta lógica o nombre del archivo fuente |
| `source_row_number` | `integer` | cuando aplica | fila física de origen, comenzando en 2 para datos CSV |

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

### 7.1 Clave primaria

```text
zona + intervalo_operacional
```

### 7.2 Campos

| Campo | Tipo | Null | Unidad | Descripción |
|---|---|---:|---|---|
| `schema_id` | `code` | no | — | `ma_interval` |
| `schema_version` | `string` | no | — | `2.0.0` |
| `run_id` | `code` | no | — | corrida de origen |
| `periodo` | `code` | no | — | `YYYYMM` |
| campos temporales comunes | — | no | — | contrato temporal |
| `zona` | `enum` | no | — | `Z2` o `Z3` |
| `barra_oferta_nombre` | `string` | no | — | Alto Jahuel o Charrúa |
| `barra_oferta_tension_kv` | `integer` | no | kV | tensión nominal |
| `cmg_usd_mwh` | `decimal` | no | US$/MWh | costo marginal fuente |
| `precio_energia_indexado_usd_mwh` | `decimal` | no | US$/MWh | precio mensual del contrato |
| `pmme_usd_mwh` | `decimal` | no | US$/MWh | PMMe contractual |
| `limite_03_usd_mwh` | `decimal` | no | US$/MWh | `0,3 × PMMe` |
| `limite_05_usd_mwh` | `decimal` | no | US$/MWh | `0,5 × PMMe` |
| `limite_15_usd_mwh` | `decimal` | no | US$/MWh | `1,5 × PMMe` |
| `limite_17_usd_mwh` | `decimal` | no | US$/MWh | `1,7 × PMMe` |
| `banda_ma` | `enum` | no | — | uno de cinco códigos canónicos |
| `pci_usd_mwh` | `decimal` | no | US$/MWh | precio auxiliar resultante de banda |
| `mai_usd_mwh` | `decimal` | no | US$/MWh | `PCi - PrecioEnergía` |
| `source_file` | `string` | no | — | fuente CMg lógica |
| `source_row_number` | `integer` | sí | — | fila de origen |

### 7.3 Invariantes

- precio indexado único por mes;
- `pci_usd_mwh` cumple la banda;
- `mai_usd_mwh = pci_usd_mwh - precio_energia_indexado_usd_mwh`;
- límites derivados desde PMMe;
- un único registro por clave.

---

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

Clave primaria de negocio:

```text
clave_retiro + intervalo_operacional
```

| Campo | Tipo | Null | Unidad | Descripción |
|---|---|---:|---|---|
| campos comunes y temporales | — | no | — | — |
| `zona` | `enum` | no | — | Z2/Z3 contractual |
| `clave_retiro` | `string` | no | — | retiro |
| `propietario_nombre_corto` | `string` | no | — | propietario |
| `metodo_asignacion` | `enum` | no | — | método |
| `energia_retiro_original_kwh` | `decimal` | no | kWh | retiro fuente |
| `factor_asignacion` | `decimal` | no | adimensional | factor mensual |
| `energia_retiro_asignada_kwh` | `decimal` | no | kWh | original × factor |

Invariante:

```text
energia_retiro_asignada_kwh
=
energia_retiro_original_kwh × factor_asignacion
```

---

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

Clave primaria:

```text
zona + barra_punto_compra + intervalo_operacional
```

| Campo | Tipo | Null | Unidad | Descripción |
|---|---|---:|---|---|
| campos comunes y temporales | — | no | — | — |
| `zona` | `enum` | no | — | Z2/Z3 |
| `barra_punto_compra` | `string` | no | — | punto de compra |
| `energia_punto_compra_kwh` | `decimal` | no | kWh | energía con signo del balance |
| `source_rows_count` | `integer` | no | filas | cantidad de contribuciones |
| `sign_convention` | `enum` | no | — | `BALANCE_WITHDRAWAL_NEGATIVE` |

El detalle de auditoría debe conservar adicionalmente:

```text
barra_retiro
clave_retiro
propietario
factor_asignacion
FR original
FR ajustado
factor_perdidas
ajuste de restricciones
```

---

## 17. Salida `dvc_interval@2.0.0`

Clave primaria:

```text
zona + barra_punto_compra + intervalo_operacional
```

| Campo | Tipo | Null | Unidad | Descripción |
|---|---|---:|---|---|
| campos comunes y temporales | — | no | — | — |
| `zona` | `enum` | no | — | Z2/Z3 |
| `barra_punto_compra` | `string` | no | — | punto de compra |
| `energia_punto_compra_kwh` | `decimal` | no | kWh | energía antes de modulación |
| `fm_punto_compra` | `decimal` | no | adimensional | `fm(k)` |
| `fm_punto_oferta` | `decimal` | no | adimensional | `fm_PO(z)` |
| `factor_modulacion` | `decimal` | no | adimensional | `fm/fm_PO` |
| `energia_equivalente_mwh` | `decimal` | no | MWh | energía de valorización |
| `mai_usd_mwh` | `decimal` | no | US$/MWh | MAi de zona e intervalo |
| `dvc_usd` | `decimal` | no | US$ | Eeq × MAi |
| `source_rows_count` | `integer` | no | filas | contribuciones a E_pc |

Invariantes:

```text
factor_modulacion = fm_punto_compra / fm_punto_oferta
energia_equivalente_mwh = energia_punto_compra_kwh × factor_modulacion / -1000
dvc_usd = energia_equivalente_mwh × mai_usd_mwh
```

---

## 18. Salida `dvc_hour@2.0.0`

Clave primaria:

```text
fecha_operacional + hora_operacional
```

| Campo | Tipo | Null | Unidad |
|---|---|---:|---|
| `periodo` | `code` | no | — |
| `fecha_operacional` | `date` | no | — |
| `hora_operacional` | `integer` | no | — |
| `hora_mes_operacional` | `integer` | no | — |
| `energia_equivalente_z2_mwh` | `decimal` | no | MWh |
| `energia_equivalente_z3_mwh` | `decimal` | no | MWh |
| `energia_equivalente_total_mwh` | `decimal` | no | MWh |
| `dvc_z2_usd` | `decimal` | no | US$ |
| `dvc_z3_usd` | `decimal` | no | US$ |
| `dvc_total_usd` | `decimal` | no | US$ |
| `ma_equivalente_z2_usd_mwh` | `decimal` | sí | US$/MWh |
| `ma_equivalente_z3_usd_mwh` | `decimal` | sí | US$/MWh |

Invariantes:

```text
energia_total = energia_z2 + energia_z3
dvc_total = dvc_z2 + dvc_z3
MAeq_z = DVC_z / Eeq_z, si Eeq_z no es cero
```

---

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

### Estado de implementación desde la Fase 5

Las salidas nuevas del motor MA cumplen el esquema canónico:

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

La capa de compatibilidad podrá exportar el esquema anterior durante el período definido por el ADR 0006. No se mantendrán aliases indefinidamente en el esquema canónico.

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
- separar código, insumos y resultados según audiencia;
- registrar hashes;
- incluir únicamente los campos necesarios;
- respetar las políticas institucionales de información.

---

## 25. Criterio de implementación

La Fase 6 de `plan0.4` implementará los schemas aquí definidos mediante modelos tipados, validadores y fixtures.

Un artefacto se considera conforme cuando:

- valida contra su modelo;
- cumple su clave primaria;
- satisface sus invariantes;
- registra versión y lineage;
- puede ser leído por un tercero sin consultar el código fuente.
