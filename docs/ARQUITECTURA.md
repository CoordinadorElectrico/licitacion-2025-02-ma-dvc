# Arquitectura técnica

## 1. Objetivo

La arquitectura separa reglas económicas, orquestación, persistencia y presentación para que el cálculo sea verificable, testeable y reutilizable. La fuente de verdad es el motor Python y su configuración; Excel es una salida de presentación y control.

## 2. Principios

1. dominio económico puro y determinista;
2. configuración contractual única;
3. dependencias orientadas hacia el dominio;
4. artefactos canónicos versionados;
5. procesamiento streaming en fronteras voluminosas;
6. corridas inmutables y publicación explícita;
7. rutas relativas, hashes y manifests;
8. fail-fast ante inputs incompletos o incoherentes;
9. compatibilidad mediante exportadores separados;
10. un solo paquete oficial externo.

## 3. Capas

```text
src/licitacion_2025_02/
├── domain/          reglas, tipos, invariantes y errores puros
├── application/     casos de uso, AppFacade, eventos y modelos de vista
├── infrastructure/  archivos, Git, Excel, hashes, ZIP y logging
├── presentation/    adaptadores CLI y, posteriormente, GUI Flet
├── steps/           adaptadores operativos de las etapas mensuales
├── pipelines/       orquestadores técnicos existentes
├── cli.py           definición pública de comandos Typer
└── __main__.py      entrada python -m
```

### 3.1 Dominio

Contiene:

- período y calendario operacional;
- contrato, licitación y referencias;
- indexación de precio;
- bandas MA, PCi y MAi;
- asignación contractual;
- FR, restricciones y pérdidas;
- modulación y energía equivalente;
- DVC intervalar y agregación horaria;
- schemas de artefactos, corridas, validación y paquetes;
- tolerancias e invariantes.

No conoce filesystem, CLI, Excel ni rutas del repositorio.

### 3.2 Aplicación

Implementa casos de uso:

- selección y validación de contrato;
- `doctor`, `plan`, `run` y reanudación;
- creación y sellado de corridas;
- validación formal;
- verificación y publicación;
- exportación v0.3;
- informe y paquete oficial;
- evaluación de rendimiento y gates.

### 3.3 Infraestructura

Aísla:

- CSV/JSON/TOML;
- escrituras atómicas;
- snapshot y content store;
- SHA-256 y manifests;
- metadatos Git;
- subprocess y logging;
- OpenPyXL/lxml;
- ZIP determinista y verificación segura;
- repositorio de corridas.

### 3.4 Steps

Los steps adaptan los procesos voluminosos y artefactos existentes al contrato de la aplicación. No deben redefinir reglas económicas que ya existen en `domain/`.

### 3.5 Presentación y fachada compartida

`AppFacade` expone requests tipados y devuelve modelos de vista inmutables. Los flujos primarios de Typer consumen esa fachada; Rich se limita a renderizar resultados y eventos bajo `presentation/cli/`.

La interfaz Flet consumirá el mismo contrato. No ejecutará `ma-dvc` como subprocess, no analizará stdout y no accederá directamente a repositorios de corridas. Los comandos forenses o de compatibilidad que aún no requiera la GUI pueden conservar su adaptador CLI directo mientras mantengan aislamiento y contrato público.

```text
CLI Typer/Rich ─┐
                ├── AppFacade → servicios de aplicación → dominio/infraestructura
GUI Flet/MD3  ──┘
```

La navegación, estados visuales, eventos e incidencias se especifican en [Experiencia de usuario y contrato de presentación](GUI_UX.md).

## 4. Grafo mensual

```text
preflight
  ↓
ma
  ↓
retiros
  ↓
asignacion_dx
  ↓
retiros_asignados
  ↓
fr
  ↓
perdidas
  ↓
energia_punto_compra
  ↓
dvc
  ↓
controles
  ↓
reportes
```

El grafo es explícito y cada etapa declara inputs, outputs, firma de caché, duración y estado.

## 5. Contexto contractual

`ProjectConfiguration` integra:

```text
contract
+ tender
+ operational calendar
+ CPI
+ modulation registry
+ validation policy
+ workflow configuration
```

El CLI descubre perfiles bajo `config/contracts/`. Las corridas se segregan por `contract_id`; una licitación nueva debe aportar su perfil y fuentes, no clonar constantes en código.

El schema productivo actual exige el conjunto exacto de zonas `Z2/Z3`. Una topología distinta requiere una evolución explícita del schema y de la agregación, no una lista hardcodeada oculta.

## 6. Motor económico

El flujo de cálculo es:

```text
CMg 15 min → precio indexado → PCi/MAi
retiro → asignación → FR → pérdidas → punto de compra
punto de compra → modulación → energía equivalente
MAi × energía equivalente → DVC 15 min → DVC hora → DVC mes
```

Aritmética contractual usa `Decimal`. Los hot paths masivos usan acceso posicional/streaming validado para evitar Pydantic por fila sin renunciar a controles de frontera y agregados.

## 7. Calendario operacional

La identidad temporal se modela con campos operacionales, no con un timestamp civil único. Esto evita colisiones y omisiones en cambios de hora.

El calendario se carga desde configuración tipada y se usa en MA, retiros, DVC, validación y reportes.

## 8. Artefactos y schemas

Los escritores canónicos producen:

```text
ma_interval@2.0.0
assigned_withdrawal_interval@2.0.0
purchase_point_energy_interval@2.0.0
dvc_interval@2.0.0
dvc_hour@2.0.0
```

Cada frontera valida encabezados, claves, tipos e invariantes. Los schemas JSON se generan desde los modelos y CI comprueba que permanezcan sincronizados.

## 9. Corridas inmutables

### 9.1 Identidad

```text
runs/<contract_id>/<YYYYMM>/<run_id>/
```

`run_id` incorpora período, fecha UTC y commit corto.

### 9.2 Inputs

Una corrida captura:

- configuración efectiva;
- referencias versionadas;
- inputs operativos mediante snapshot o referencia verificada;
- código fuente y lockfile;
- entorno y Git;
- relación con una corrida padre cuando aplica.

### 9.3 Sellado

Al finalizar:

1. se inventarían outputs e intermedios;
2. se calculan SHA-256 y hashes combinados;
3. se genera `run_manifest.json`;
4. se genera `run_manifest.sha256`;
5. la corrida deja de ser mutable.

Un `run_state.json` puede existir durante la ejecución y desaparecer al sellar; el manifest es la identidad autoritativa final.

## 10. Reanudación sin mutación

`--resume` y `--parent-run` crean una corrida nueva. Los artefactos reutilizados quedan registrados con origen y hash. Una ejecución parcial no modifica la corrida padre.

## 11. Validación y verificación

La validación formal evalúa datos y resultados antes del sellado. La verificación post-sellado comprueba integridad física y manifest.

Esta separación evita una dependencia circular: el reporte de validación no puede afirmar el hash final de un manifest que todavía no existe. `validate run` reúne ambos ámbitos para la decisión de publicación.

## 12. Publicación

`publish` copia una corrida elegible a:

```text
runs/_published/<contract_id>/<YYYYMM>/<run_id>/
```

La publicación:

- no modifica la corrida fuente;
- tiene manifest propio;
- registra `supersedes_run_id` cuando corresponde;
- actualiza solo `current.json`;
- puede verificarse independientemente.

## 13. Paquete oficial

El paquete se construye únicamente desde la publicación vigente.

```text
published run
  → informe values-only
  → datos y metadata externos
  → software/lockfile/SBOM
  → manifest y checksums
  → ZIP determinista + sidecar SHA-256
```

Los resúmenes internos se proyectan de forma determinista para retirar rutas locales del host. Los CSV canónicos no se recalculan.

El staging usa nombres temporales cortos para compatibilidad Windows. Esos nombres no forman parte del ZIP ni del manifest.

## 14. Excel

OpenPyXL en modo `write_only` y `lxml` serializan reportes voluminosos. El workbook oficial:

- se construye desde resultados existentes;
- no contiene fórmulas económicas;
- no puede alterar el motor;
- incorpora parámetros, controles, fuentes y manifest;
- se verifica como parte del paquete.

## 15. Rendimiento

El rendimiento es un requisito de publicación:

- presupuestos absolutos en `config/performance/budgets.toml`;
- benchmarks sintéticos pequeños en CI;
- comparación formal cold/warm en la misma máquina;
- medición de wall time, filas/s y peak RSS;
- optimización solo después de perfilar;
- paridad económica obligatoria después de cualquier cambio.

La ruta DVC optimizada evita renormalización repetida, usa streaming y backend `lxml` para Excel.

## 16. Compatibilidad

La compatibilidad con v0.3 se implementa mediante un exportador desde una corrida canónica. El código histórico no se incluye en el wheel ni en el paquete oficial.

Los scripts históricos fueron retirados del árbol productivo; la trazabilidad permanece en Git y la compatibilidad se implementa mediante exportadores soportados.

## 17. Seguridad

Controles relevantes:

- no incluir inputs raw en el paquete;
- no aceptar rutas absolutas o `..` dentro de ZIP;
- límites de archivos, tamaño y ratio de compresión;
- rechazo de symlinks, miembros duplicados y archivos inesperados;
- sanitización de rutas personales;
- wheel construido en staging aislado;
- Git limpio para empaquetar;
- SHA-256 de todos los miembros declarados.

## 18. Portabilidad

El núcleo se prueba en Windows y Linux con Python 3.12. Las funciones específicas de Windows se aíslan y tipan para ambos targets.

Las rutas internas se mantienen relativas. El repositorio se recomienda en una ruta corta en Windows.

## 19. Decisiones arquitectónicas

Los motivos, alternativas y consecuencias se registran en `docs/adr/`:

1. motor económico en Python;
2. calendario operacional como identidad temporal;
3. política de insumos binarios;
4. schemas versionados;
5. corridas inmutables y publicación;
6. compatibilidad y deprecación;
7. paquete oficial único.

## 20. Extensión a otras licitaciones

Una licitación compatible debe aportar:

- contrato y tender tipados;
- puntos eléctricos, zonas y distribuidores;
- fuentes y vigencias;
- capacidades activadas;
- reglas de asignación y transformación;
- schemas compatibles o una versión nueva;
- golden y evidencia propia.

La reutilización es configuración más evolución explícita del schema; no consiste en cambiar nombres o precios dentro de scripts.

### Adaptador Flet de escritorio

```text
Typer/Rich ─┐
            ├── AppFacade ── casos de uso ── dominio/infraestructura
Flet/MD3 ───┘
```

`presentation/gui` contiene rutas, sistema visual, estado, controlador, bridge de fachada y vistas. Flet no se importa desde dominio, aplicación o infraestructura. Las tareas largas se ejecutan fuera del hilo visual; el controlador admite una sola operación productiva activa y consume eventos estructurados del núcleo.

## Distribución Windows autocontenida

`tools/build/windows_portable.py` crea un proyecto Flet mínimo desde el código versionado, fija Python/Flet/Flutter, compila la aplicación Windows y copia el bundle completo. Luego agrega únicamente configuración, referencias y plantillas autorizadas; excluye datos mensuales, runs, outputs y artefactos locales.

```text
commit limpio → staging mínimo → flet build windows → bundle x64
→ runtime VC++ app-local → recursos autorizados → firma/antivirus
→ SBOM + provenance + checksums → ZIP determinista → smoke sin Python externo
```

`portable.py` resuelve la raíz junto al EXE, valida recursos y crea un workspace externo sin modificar el directorio de instalación. La CI Windows ejecuta el build real, verificación estructural y smoke desde una ruta con espacios y acentos.

## Runtime operacional de la distribución portable

El EXE, sus DLL y recursos forman un bundle verificable y no se modifican durante la operación. Al iniciar, `operational_root.prepare_operational_root()` materializa código y recursos versionados en el workspace externo, bajo `runtime/<version>`. La GUI construye `AppFacade` desde esa raíz escribible; los inputs mensuales se incorporan allí y las corridas/packages permanecen en carpetas hermanas del workspace.

```text
MA-DVC.exe + bundle verificado
        │ bootstrap
        ▼
workspace/runtime/0.5.0  ← inputs operacionales
        │ AppFacade
        ├── workspace/runs
        ├── workspace/packages
        ├── workspace/logs
        └── workspace/exports
```

Este límite evita alterar checksums del producto, permite actualizar el portable sin perder histórico y mantiene CLI/GUI sobre el mismo layout.
