# Contrato de datos canónico

## 1. Propósito

Este documento define las convenciones comunes de inputs, artefactos productivos, manifests y compatibilidad. Los JSON Schema bajo `config/schemas/` y los modelos Pydantic del paquete son la fuente ejecutable del contrato.

La documentación evita duplicar listas extensas de columnas que ya están versionadas en schemas. Cuando exista una diferencia, prevalece el schema identificado por `artifact_type@schema_version`.

## 2. Convenciones generales

| Aspecto | Regla |
|---|---|
| CSV | delimitador `;`, encoding UTF-8, encabezado obligatorio |
| JSON | UTF-8, objeto raíz salvo schema que indique otra cosa |
| Nombres | `snake_case` en artefactos canónicos |
| Decimales | punto como separador; sin formato de miles |
| Fechas | ISO `YYYY-MM-DD` |
| Períodos | `YYYYMM` en artefactos y `YYYY-MM` aceptado por CLI |
| Zonas productivas actuales | `Z2`, `Z3` |
| Hash | SHA-256 en minúsculas o mayúsculas equivalentes |
| Rutas registradas | relativas y portables; sin rutas personales en paquetes externos |
| Nulos | solo donde el schema lo permite; no usar strings vacíos como sustituto universal |

## 3. Identidad temporal

### 3.1 Intervalo operacional

La clave común es:

```text
fecha_operacional + hora_operacional + cuarto_hora
```

El identificador serializado es `intervalo_operacional`. `timestamp_referencia` es auxiliar y puede ser ambiguo en un cambio de hora.

### 3.2 Hora operacional

La clave horaria es:

```text
fecha_operacional + hora_operacional
```

`hora_mes_operacional` es un correlativo observado, no una transformación ingenua de timestamp.

## 4. Metadatos comunes

Los artefactos canónicos declaran, según corresponda:

| Campo | Significado |
|---|---|
| `schema_version` | versión semántica del schema |
| `artifact_type` | tipo estable del artefacto |
| `periodo` | mes `YYYYMM` |
| `zona` | `Z2` o `Z3` |
| `metodologia_calculo` | identificador metodológico |
| `motor_calculo` | implementación que produjo la fila |
| `source_rows_count` | filas fuente consolidadas |

`run_id`, commit, hashes y entorno se registran en manifests; no se repiten necesariamente en cada fila masiva.

## 5. Inputs principales

### 5.1 CMg fuente

Ruta mensual:

```text
data/raw/<YYYYMM>/cmg/cmg<YYMM>_15min_formateado.csv
```

Campos mínimos esperados incluyen barra, tensión, fecha, hora, minuto, cuarto de hora y CMg en USD/MWh. El preflight valida cobertura temporal, barras de oferta y estructura.

### 5.2 Retiros regulados

```text
data/raw/<YYYYMM>/balance/Medidas_Valorizadas_15min_Norte Distribución.csv
data/raw/<YYYYMM>/balance/Medidas_Valorizadas_15min_Sur Distribución.csv
```

Se filtran registros `tipo = R` y propietarios definidos por el maestro contractual.

### 5.3 Asignación DX

```text
inputs/monthly/<YYYYMM>/dvc/asignacion_dx/Asignacion DX <YYMM>Def.csv
```

Define factores mensuales para distribuidoras con método `mcyf`. CGE usa asignación directa según la configuración de licitación.

### 5.4 Dimensiones contractuales CNE

```text
inputs/master/dvc/dimensiones_contractuales_licitacion_2025_02.csv
```

El maestro identifica explícitamente cada `nombre_corto` mediante concesionaria, distribuidora, grupo de balance, zona, bloque A/B/C, método y vigencia. El código y suministrador recibidos desde Asignación DX se conservan como evidencia fuente, se reconstruyen mediante contexto contractual confiable y sólo se propagan si coinciden con la whitelist cerrada de 24 códigos.

El bloque contractual no se deduce desde sufijos durante la operación. `grupo_balance_id` reúne A/B/C para trazabilidad y `concesionaria_id` representa la identidad utilizada por el resumen contractual final. La whitelist literal y los aliases ejecutables viven en `domain/canonical_contract_codes.py`; ningún código fuera de esos 24 valores es válido.

Una normalización determinística registra origen, salida y motivo. Una identidad ambigua —por ejemplo, CGE sin zona o un código sin `BB/BV`— bloquea la corrida y requiere revisión; no se adivinan componentes.

El perfil estructural de enero-junio se conserva en:

```text
tests/golden/2026S1/contractual_profile_v1.json
```

Ese perfil contiene hashes, cobertura, códigos exactos, aliases y conteos; no versiona energía ni copia filas mensuales.

### 5.5 Referencias semestrales y anuales

Los catálogos de puntos de retiro/compra, FR, pérdidas y restricciones CGE se ubican bajo `inputs/semester/` e `inputs/annual/`. Su identidad forma parte del manifest de la corrida.

## 6. Artefactos canónicos

### 6.1 `ma_interval@2.0.0`

| Elemento | Definición |
|---|---|
| Propósito | Precio, banda, PCi y MAi por zona e intervalo |
| Clave | `zona + intervalo_operacional` |
| Unidad económica | US$/MWh |
| Schema | `config/schemas/artifacts/ma_interval_v2.schema.json` |
| Salidas | `mai_15min__z2__YYYYMM.csv`, `mai_15min__z3__YYYYMM.csv` |

Invariantes:

- zonas exactas y barras de oferta configuradas;
- `mai_usd_mwh = pci_usd_mwh - precio_energia_indexado_usd_mwh`;
- banda coherente con CMg y umbrales;
- una sola fila por clave.

`fuente_cmg` es trazabilidad de la corrida; dos runs pueden diferir en esa ruta aunque el archivo CMg y todos los valores económicos sean idénticos.

### 6.2 `assigned_withdrawal_interval@2.0.0`

| Elemento | Definición |
|---|---|
| Propósito | Retiro atribuible al contrato a 15 minutos |
| Clave | `zona + clave + intervalo_operacional` |
| Unidad | kWh |
| Schema | `config/schemas/artifacts/assigned_withdrawal_interval_v2.schema.json` |

Invariantes:

- factor en `[0, 1]` dentro de tolerancia;
- signo fuente preservado;
- método `DIRECTO` o `ASIGNACION_DX` coherente con la distribuidora.

### 6.3 `purchase_point_energy_interval@2.0.0`

| Elemento | Definición |
|---|---|
| Propósito | Energía referenciada y con pérdidas en punto de compra |
| Clave | `zona + barra_punto_compra + intervalo_operacional` |
| Unidad | kWh |
| Schema | `config/schemas/artifacts/purchase_point_energy_interval_v2.schema.json` |

Invariantes:

- FR no negativo y suma ajustada igual a 1;
- factor de pérdidas positivo;
- punto de compra permitido para la zona/distribuidora;
- cardinalidad y energía reconciliadas con retiros asignados.

### 6.4 `dvc_interval@2.0.0`

| Elemento | Definición |
|---|---|
| Propósito | Energía equivalente, MAi y DVC por punto de compra e intervalo |
| Clave | `zona + barra_punto_compra + intervalo_operacional` |
| Unidades | MWh, US$/MWh, US$ |
| Schema | `config/schemas/artifacts/dvc_interval_v2.schema.json` |
| Salida | `dvc_15min__YYYYMM.csv` |

Invariante central:

```text
dvc_usd = energia_equivalente_mwh × mai_usd_mwh
```

### 6.5 `dvc_hour@2.0.0`

| Elemento | Definición |
|---|---|
| Propósito | Consolidación horaria posterior a la valorización |
| Clave | `fecha_operacional + hora_operacional` |
| Schema | `config/schemas/artifacts/dvc_hour_v2.schema.json` |
| Salida | `dvc_horario__YYYYMM.csv` |

Invariantes:

- suma de DVC intervalar por zona y hora;
- suma de energía equivalente intervalar;
- `dvc_total_usd = dvc_z2_usd + dvc_z3_usd`;
- MA equivalente nulo cuando la energía de la zona es cero.

### 6.6 Artefactos contractuales CNE `@1.0.0`

La ruta `v0.5.0` conserva la identidad contractual antes de FR/pérdidas y hasta la valorización DVC.

| Artefacto | Grano | Unidad |
|---|---|---|
| `contract_portion@1.0.0` | propietario + código CNE + suministrador | factor mensual |
| `assigned_withdrawal_contract_interval@1.0.0` | identidad CNE + retiro + intervalo | kWh |
| `purchase_point_contract_energy_interval@1.0.0` | identidad CNE + punto de compra + intervalo | kWh |
| `dvc_contract_interval@1.0.0` | identidad CNE + punto de compra + intervalo | MWh, US$/MWh, US$ |

Schemas versionados:

```text
config/schemas/artifacts/contractual/
```

Dimensiones preservadas:

```text
concesionaria + distribuidora operacional + grupo de balance + bloque
+ código_contrato_cne exacto + suministrador exacto + zona + intervalo
```

Regla de agregación: el MA se aplica a cada identidad contractual antes de consolidar. Los bloques A/B/C y los distintos códigos no se suman para calcular el DVC detallado. El artefacto `dvc_interval@2.0.0` y el resumen mensual se proyectan desde el DVC contractual ya valorizado.

El resumen CNE mensual agrupa finalmente por:

```text
concesionaria + código_contrato_cne + suministrador
```

y debe conciliar con los artefactos agregados dentro de las tolerancias gobernadas.

## 7. Resúmenes y reports

Los JSON de resumen contienen métricas, parámetros, metodología, fuentes y calendario. Dentro de una corrida pueden incluir rutas locales relativas al workspace.

En el paquete externo se publica una proyección sanitizada:

- se preservan métricas, valores, hashes y nombres de fuente;
- se eliminan rutas absolutas del host;
- los CSV canónicos permanecen sin transformación económica;
- el manifest del paquete conserva el vínculo con la publicación original.

El Excel oficial es values-only y no se considera un artefacto canónico de cálculo.

## 8. Manifests de corrida

### 8.1 `run_manifest@1.0.0`

Schema:

```text
config/schemas/runs/run_manifest_v1.schema.json
```

Registra:

- identidad del contrato, licitación, período y `run_id`;
- estado, completitud y publicabilidad;
- aplicación, Python, plataforma y Git;
- política de snapshot;
- archivos con rol, ruta lógica, SHA-256, tamaño y reutilización;
- stages, métricas, warnings y errores;
- hash combinado de inputs y outputs.

Una corrida sellada tiene `run_manifest.sha256`. El manifest no debe editarse después del sellado.

### 8.2 Publicación

`publication_manifest@1.0.0` registra la copia inmutable publicada, la corrida fuente, el reemplazo de una publicación previa y el conjunto de archivos verificados.

`current.json` identifica la publicación vigente. Los aliases `latest/current/published` se guardan en `runs/_indexes/.../aliases.json`; el batch reanudable vive en `runs/_batches/.../batch_manifest.json`. Ninguno sustituye manifests inmutables de corrida o publicación.

### 8.3 Verificación

`verification_report@1.0.0` informa:

- archivos revisados y bytes;
- faltantes;
- hashes distintos;
- rutas inseguras;
- archivos inesperados;
- warnings y errores.

## 9. Manifest del paquete oficial

Schema:

```text
config/schemas/runs/official_package_manifest_v1.schema.json
config/schemas/runs/run_manifest_v2.schema.json
config/schemas/runs/economic_validation_record_v1.schema.json
config/schemas/runs/performance_assessment_record_v1.schema.json
config/schemas/runs/publication_eligibility_decision_v1.schema.json
config/schemas/runs/package_record_v1.schema.json
```

Contiene:

- `package_id`, tipo y estado;
- corrida y publicación fuente;
- commit del cálculo y commit del empaquetador;
- hashes de manifests y output set;
- archivos internos, roles, tamaños y SHA-256;
- resumen de validación;
- identificación del software, wheel, source archive y SBOM;
- hash combinado del conjunto de contenidos.

El SHA-256 del ZIP se entrega en un sidecar externo para evitar una dependencia circular.

## 10. Versionado

Se usa versionado semántico del schema:

- `MAJOR`: cambio incompatible de campos, significado, clave o unidad;
- `MINOR`: campos opcionales compatibles;
- `PATCH`: aclaración o restricción que no cambia consumidores válidos.

La versión del software y la del schema evolucionan por separado.

Un cambio incompatible requiere:

1. nuevo schema;
2. modelo y escritor/lector correspondientes;
3. estrategia de migración o exportador;
4. pruebas de compatibilidad;
5. actualización de documentación.

## 11. Compatibilidad v0.3

La compatibilidad se entrega mediante:

```bat
ma-dvc export <periodo> --contract <contract_id> --schema v0.3 --run <run_id>
```

Reglas:

- parte de una corrida validada;
- no recalcula MA/DVC;
- no se usa como input productivo nuevo;
- aliases históricos se documentan en el manifest de exportación;
- el schema canónico no adopta nombres ambiguos para evitar romper un consumidor anterior.

## 12. Rechazo de datos

Se rechaza, entre otros:

- archivo sin encabezado o con orden incorrecto;
- campo obligatorio vacío;
- decimal no parseable;
- zona o barra no configurada;
- clave temporal duplicada;
- ventana CPI incompleta;
- factor fuera de rango;
- suma FR fuera de tolerancia;
- cardinalidad temporal incompleta;
- unidad o signo incoherente;
- hash o tamaño distinto del manifest;
- ruta absoluta o insegura en un paquete externo.

## 13. Seguridad y confidencialidad

Los inputs mensuales y otros datos operativos pueden estar sujetos a restricciones institucionales. No se incorporan al repositorio ni al paquete externo.

Para replicación se distribuye el inventario de hashes y la configuración necesaria. El replicador autorizado debe obtener los inputs por un canal aprobado y demostrar coincidencia SHA-256.

## 14. Uso correcto

- Consumidores de datos: validar `artifact_type` y `schema_version` antes de leer.
- Operadores: no editar salidas para corregir un error; ejecutar otra corrida.
- Desarrolladores: no duplicar constantes contractuales en código.
- Revisores: usar manifests y artefactos canónicos, no inferir resultados desde el formato visual del Excel.

La metodología asociada se describe en [ESPECIFICACION_METODOLOGICA.md](ESPECIFICACION_METODOLOGICA.md). La publicación y el paquete se detallan en [PUBLICACION_RESULTADOS.md](PUBLICACION_RESULTADOS.md).

## Ingreso de inputs en `v0.5.0`

El contrato de datos incorpora un inventario tipado por período. Cada requisito declara `key`, etiqueta, categoría, extensión permitida y destino canónico. El ingreso valida existencia, tamaño no nulo, extensión y SHA-256; un reemplazo exige confirmación.

Para `2026-07` las claves son:

```text
cmg_15min
balance_norte
balance_sur
asignacion_dx
fr_semester
withdrawal_dictionary
purchase_points
```

La selección de un archivo no cambia su semántica ni infiere nombres contractuales: solo lo incorpora al destino definido por el contrato.
