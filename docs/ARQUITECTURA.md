# Arquitectura técnica

## Licitación de Suministro 2025/02 — MA y DVC

La aplicación separa reglas económicas, orquestación, infraestructura y reportes. El objetivo es que cada resultado pueda reproducirse desde insumos identificados, una configuración contractual versionada y un conjunto de transformaciones determinísticas.

## 1. Principios

1. El cálculo económico se ejecuta en Python.
2. La granularidad productiva es quinceminutal; la hora es una consolidación posterior.
3. `intervalo_operacional` es la identidad temporal canónica.
4. Los parámetros contractuales provienen de un perfil TOML tipado.
5. Las fronteras entre etapas utilizan artefactos CSV con schema versionado.
6. Las reglas del dominio son funciones pequeñas, sin lectura ni escritura de archivos.
7. Las salidas se escriben de forma atómica.
8. Excel se utiliza para presentación y controles independientes, no como fuente de verdad del cálculo.

## 2. Capas

```text
src/licitacion_2025_02/
├── domain/          reglas económicas y modelos puros
├── application/     composición de casos de uso
├── infrastructure/  archivos, configuración, hashes, logging y Excel
├── steps/           fronteras operativas ejecutables
├── pipelines/       orquestación de alto nivel
├── reporting/       reservado para reportes especializados
└── legacy/          referencia histórica fuera del producto distribuible
```

### Dominio

El dominio no conoce rutas, CSV, Excel ni consola.

```text
period.py       período mensual
calendar.py     calendario operacional
contract.py     configuración contractual tipada
pricing.py      indexación y PrecioEnergía
ma.py           PCi y MAi
allocation.py   asignación contractual de energía
referencing.py  distribución mediante FR y restricciones
losses.py       factores de pérdidas
modulation.py   fm del punto de compra y punto de oferta
energy.py       energía en punto de compra y energía equivalente
dvc.py          valorización intervalar y consolidación horaria
artifacts.py    contratos tabulares productivos v2
```

### Aplicación

Compone funciones del dominio para resolver casos de uso completos sin mezclar lógica económica con detalles de archivos.

```text
project_configuration.py  carga del perfil contractual y referencias
dvc_engine.py              FR, pérdidas, energía equivalente y DVC
artifact_adapters.py       adaptación a schemas canónicos
legacy_export.py           exportación explícita de layout v0.3
run_context.py             contexto mínimo de ejecución
```

### Infraestructura

Contiene detalles técnicos sustituibles:

```text
config.py          lectura y escritura de configuración
paths.py           rutas del proyecto
csv_io.py          CSV y parsing controlado
artifact_io.py     lectura/escritura estricta de artefactos v2
hashing.py         SHA-256
logging.py         logging común
workbook_io.py     persistencia atómica de Excel
excel.py           control opcional mediante Excel COM
```

### Steps

Los scripts de `steps/` son adaptadores operativos. Sus responsabilidades son:

```text
leer insumos
→ validar contratos de datos
→ invocar servicios de aplicación/dominio
→ escribir artefactos y manifests
```

No deben implementar fórmulas económicas propias.

## 3. Flujo productivo

```text
CMg 15min
→ PrecioEnergía, PCi y MAi en Python
→ retiros regulados 15min
→ factores de asignación DX
→ retiros asignados 15min
→ factores de referenciación
→ pérdidas zonales
→ energía en punto de compra 15min
→ modulación fm/fmPO
→ energía equivalente 15min
→ DVC 15min
→ DVC horario operacional
→ DVC mensual
```

La consolidación horaria ocurre después de valorizar cada intervalo.

## 4. Motor DVC modular

La construcción de energía y DVC se compone de reglas explícitas:

```text
E_asignada = E_retiro × factor_asignacion
E_referenciada_k = E_asignada × FR_k
E_punto_compra_k = E_referenciada_k × factor_perdidas
factor_modulacion_k = fm_k / fm_PO
Eeq_k [MWh] = E_punto_compra_k [kWh] × factor_modulacion_k × signo / 1000
DVC_k [US$] = Eeq_k [MWh] × MAi [US$/MWh]
```

Para la Licitación 2025/02, la convención contractual utiliza:

```text
signo = -1
kWh por MWh = 1000
```

Estos valores provienen del perfil contractual, no de constantes distribuidas en los scripts.

## 5. Configuración contractual

La fuente principal es:

```text
config/contracts/licitacion_2025_02.toml
```

El perfil contiene precio base, coeficientes, PMMe, puntos de oferta, vigencia y convenciones DVC. Las referencias de CPI, calendario y modulación se declaran en registros versionados.

El núcleo está diseñado para reutilizarse con otra licitación que mantenga la misma estructura metodológica. Una nueva configuración debe aportar:

```text
identidad y vigencia contractual
precio base e índices
PMMe y multiplicadores
puntos de oferta
convención de signo y unidades
referencias CPI y modulación
maestros y restricciones aplicables
```

La selección de perfiles contractuales desde el CLI y la separación de corridas por contrato se completarán en las fases de orquestación y corridas inmutables.

## 6. Artefactos canónicos

Las fronteras productivas usan schema `2.0.0`:

```text
ma_interval
assigned_withdrawal_interval
purchase_point_energy_interval
dvc_interval
dvc_hour
```

Cada archivo declara `schema_version` y `artifact_type`, usa encabezados exactos y se valida fila por fila. La compatibilidad con layout v0.3 se genera mediante exportación explícita; no se mantiene mezclada en los artefactos productivos.

## 7. Calendario operacional

La clave temporal es:

```text
fecha_operacional + hora_operacional + cuarto_hora
```

El timestamp es auxiliar. Esta decisión permite representar días de 23, 24 o 25 horas sin colapsar intervalos ambiguos.

## 8. Excel

La plantilla:

```text
templates/ma/MA_Licitacion2025_02_template.xlsx
```

sigue siendo necesaria para conservar el formato institucional del reporte MA y para el control opcional Python/Excel. Ya no contiene la fuente productiva de parámetros ni ejecuta el cálculo económico oficial.

Por tanto:

```text
cálculo      → Python y configuración contractual
reporte      → plantilla Excel
control      → Excel opcional
```

Si en el futuro se reemplaza el diseño del reporte, el motor económico no cambia.

## 9. Componentes históricos

Los scripts horarios anteriores y la herramienta de comparación histórica se conservan únicamente en:

```text
src/licitacion_2025_02/legacy/
```

El paquete distribuible los excluye. La trazabilidad completa permanece disponible mediante los tags y el historial Git.

## 10. Corridas inmutables

La unidad de reproducibilidad es una corrida sellada:

```text
runs/
├── _objects/sha256/                 almacén deduplicado por contenido
├── _published/<contrato>/<periodo>/ publicaciones explícitas
└── <contrato>/<periodo>/<run_id>/
    ├── inputs/
    │   ├── snapshots/               insumos inmovilizados
    │   ├── source/                  código y configuración fuente
    │   ├── effective/               configuración reescrita para la corrida
    │   └── environment/             Git, Python y dependencias
    ├── intermediate/                staging y processed de la corrida
    ├── outputs/                     reportes y artefactos finales
    ├── logs/stages/                 stdout/stderr persistente por etapa
    ├── validation/                  controles y conciliaciones
    ├── internal/                    caché y estado técnico no publicable
    ├── run_manifest.json
    └── run_manifest.sha256
```

El `run_id` identifica un intento. La creación es exclusiva y una carpeta existente nunca se
reutiliza. Los insumos se almacenan por SHA-256 y se materializan mediante hardlink cuando el
filesystem lo permite; en caso contrario se copian y se verifica nuevamente tamaño y hash.

El manifest registra identidad Git, working tree, versión, operador, host, Python, dependencias,
hashes agregados de configuración, código, insumos y outputs, schemas, métricas, tiempos,
advertencias, errores y lineage. El modo `reference` conserva referencias externas, pero produce
una corrida deliberadamente no publicable.

## 11. Reanudación sin mutación

`--resume` no continúa escribiendo dentro de la corrida fallida. Crea un nuevo `run_id`, verifica la
corrida padre y reutiliza mediante hashes únicamente los artefactos de etapas aprobadas. El lineage
queda declarado en el manifest hijo.

Una ejecución parcial exige una corrida padre compatible. Se rechaza si cambió el contrato, el
período, el commit, la configuración o los hashes de entrada.

## 12. Verificación y publicación

`ma-dvc verify` comprueba manifest, sidecar, tamaños, SHA-256, rutas seguras, archivos inesperados y
referencias externas. Para ZIP aplica además límites de cantidad de miembros, tamaño descomprimido,
tamaño individual, cifrado, symlinks, duplicados y razón de compresión.

Una corrida sellada llega como máximo a `VALIDATED`. La publicación no modifica su manifest: crea
una copia inmutable verificada y un `publication_manifest.json` con estado `PUBLISHED`. Solo
`current.json` es un puntero mutable hacia la publicación vigente.

## 13. Paquete oficial externo

`ma-dvc package` consume únicamente la publicación `current` verificada. Construye un único ZIP
mensual determinístico con informe, artefactos canónicos, parámetros, controles, manifests,
configuración fuente, schemas y software reproducible. El generador registra por separado el
commit de cálculo y el commit empaquetador, rechaza rutas personales y material transitorio, y
produce un sidecar SHA-256 externo. `ma-dvc verify` valida el paquete sin extraerlo.

## 14. Rendimiento como requisito de publicación

Las métricas de los motores rápidos incorporados en Fase 8 se registran dentro del manifest. La
política `config/performance/budgets.toml` impide publicar una corrida con regresiones críticas
absolutas. La comparación formal v0.3 frente a v0.4 utiliza la misma máquina, los mismos insumos y
repeticiones frías/calientes; v0.4 no se acepta si resulta más lenta.

## 15. Evolución pendiente de v0.4.0

```text
curaduría documental y gobernanza externa
UAT enero-junio por una segunda persona
release v0.4.0 y publicación controlada
```

## 16. Controles formales y compatibilidad

La validación formal se ejecuta sobre los artefactos efectivos del workspace inmutable. El motor
usa escáneres posicionales y acumuladores streaming para no reintroducir la regresión de
rendimiento eliminada en Fase 8. Las invariantes críticas se verifican sobre todas las filas y la
validación estructural Pydantic se aplica de forma muestral y sistemática.

El informe formal distingue:

```text
preseal_eligibility     controles y gates antes de sellar
postseal_verification  manifest, sidecar, tamaños y SHA-256 después de sellar
```

Una publicación exige ambos niveles, performance gate aprobado, Git limpio, corrida completa y
snapshot `content_store`.

`TenderSpecification` modela licitaciones de forma parametrizable. El runtime de v0.4.0 continúa
soportando productivamente la topología Z2/Z3 de 2025/02; perfiles draft con otras zonas se cargan
pero son rechazados por el capability gate hasta evolucionar los schemas y motores multi-zona.

La exportación v0.3 es una proyección de ocho artefactos canónicos desde una corrida validada. No
invoca código legacy ni recalcula resultados. Su manifest registra fuentes, hashes, filas,
`output_set_sha256` y la semántica de `precio_contrato_usd_mwh` como alias histórico de PCi.
