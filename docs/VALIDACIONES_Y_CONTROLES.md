# Validaciones y controles

## 1. Objetivo

Este documento describe los controles que protegen configuración, inputs, metodología, resultados, integridad, rendimiento y distribución. La aceptación no depende de una única prueba: combina validación económica, schemas, tests, hashes, CI y revisión operativa.

## 2. Estados

| Estado | Significado |
|---|---|
| `PASS` | control aprobado |
| `WARNING` | condición informativa permitida por política; requiere lectura |
| `FAIL` | condición crítica; bloquea corrida, publicación o paquete |

La política actual permite warnings explícitos, pero la aceptación oficial exige ausencia de fallos y cumplimiento de los gates obligatorios.

## 3. Ciclo de control de una corrida

```text
config check
  → doctor
  → plan
  → preflight
  → cálculo y controles por etapa
  → validación formal pre-sellado
  → manifest y sellado
  → verificación post-sellado
  → validate run [economía]
  → performance assess [métricas selladas]
  → publication eligibility
  → finalize run [publish + package + verify]
```

### 3.1 Validación pre-sellado

Genera:

```text
validation/validation_report.json
validation/validation_report.csv
validation/validation_report.xlsx
```

Evalúa los resultados calculados antes de que el manifest final exista. Por diseño, la decisión interna puede registrar `postseal_verification_status = PENDING`.

### 3.2 Verificación post-sellado

Comprueba:

- manifest y sidecar;
- archivos faltantes o inesperados;
- SHA-256 y tamaños;
- rutas relativas;
- conjunto de outputs;
- inmutabilidad física de la corrida.

### 3.3 Decisión integrada

```bat
ma-dvc validate run <periodo> --contract <contract_id> --run <run_id>
```

Registra la validez económica/funcional sin mezclar performance. `performance assess` crea evaluaciones inmutables desde métricas ya selladas; una evaluación nueva conserva la anterior y no recalcula MA/DVC. La elegibilidad combina ambos estados con integridad, Git y snapshot.

## 4. Controles de configuración

```bat
ma-dvc config check --contract licitacion_2025_02
```

Verifica:

- coeficientes de indexación suman 1;
- ventana CPI base completa;
- cobertura CPI disponible para el período solicitado;
- umbrales MA derivados desde PMMe;
- contrato y tender coherentes;
- vigencia de suministro;
- proveedor, precio, moneda y ofertas;
- zonas y puntos de oferta;
- capacidades soportadas por el runtime;
- calendario y modulación con cobertura;
- integridad SHA-256 de referencias;
- política de paquete oficial.

Una advertencia de CPI futuro no invalida los meses ya cubiertos; no permite ejecutar un período cuya ventana esté incompleta.

## 5. `doctor` y `plan`

### 5.1 Doctor

```bat
ma-dvc doctor <periodo> --contract <contract_id>
```

Revisa:

- versión de Python y aplicación;
- permisos y rutas;
- Git y working tree;
- inputs mensuales/semestrales/anuales;
- configuración seleccionada;
- longitud de rutas Windows;
- capacidad de crear corrida y outputs;
- disponibilidad de herramientas auxiliares.

### 5.2 Plan

```bat
ma-dvc plan <periodo> --contract <contract_id>
```

Evalúa el grafo, dependencias, firmas de caché, inputs faltantes y outputs existentes sin ejecutar.

## 6. Controles metodológicos

### 6.1 Precio e indexación

- ventana base y mensual completas;
- meses consecutivos y rezago correcto;
- fuente CPI y hash registrados;
- `Index_2(0) != 0`;
- precio indexado positivo;
- coeficientes aplicados según contrato.

### 6.2 MA

- PMMe y umbrales derivados;
- clasificación de los cinco tramos y bordes;
- `MAi = PCi − PrecioEnergía`;
- cobertura exacta de zonas e intervalos;
- CMg fuente correspondiente al punto de oferta;
- ausencia de duplicados temporales.

### 6.3 Retiros y asignación

- propietarios del universo contractual;
- tipo de registro regulado;
- factor de asignación en `[0, 1]`;
- método directo para CGE;
- método Asignación DX para el resto configurado;
- conciliación de energía fuente y asignada;
- grupos incompletos rechazados o reportados según política.

### 6.4 FR, pérdidas y modulación

- FR no negativos;
- suma ajustada igual a 1 dentro de `1e-6`;
- restricciones CGE aplicadas y reescaladas;
- factores de pérdidas positivos;
- dataset de modulación vigente;
- `fm_k` y `fm_PO` positivos;
- cobertura de barras de compra/oferta.

### 6.5 DVC

- cruce por zona e intervalo operacional;
- energía equivalente con signo/unidad configurados;
- `DVC = Eeq × MAi` por fila;
- consolidación horaria igual a suma 15 min;
- total por zona y total mensual reconciliados;
- MA equivalente nulo cuando la energía es cero;
- cardinalidad temporal coherente con el calendario.

## 7. Tolerancias gobernadas

Fuente:

```text
config/validation/default.toml
```

| Tolerancia | Valor |
|---|---:|
| decimal general | `1e-9` |
| precio US$/MWh | `1e-9` |
| suma FR | `1e-6` |
| energía kWh | `0.001` |
| energía MWh | `0.000001` |
| DVC US$ | `0.01` |

Estas tolerancias no se aumentan para hacer pasar una prueba. Un cambio requiere justificación, revisión y evidencia histórica.

## 8. Schemas

Generación y control:

```bat
uv run --locked python tools\config\generate_schemas.py --check
uv run --locked python tools\schemas\generate_artifact_schemas.py --check
uv run --locked python tools\schemas\generate_run_schemas.py --check
uv run --locked python tools\schemas\generate_validation_schemas.py --check
```

CI falla si los modelos y JSON Schema divergen.

## 9. Pruebas automatizadas

### 9.1 Unitarias

Cubren:

- período y calendario;
- indexación y MA;
- asignación, FR, pérdidas y modulación;
- DVC;
- artefactos y schemas;
- corridas, manifests y paquetes;
- parsers, escrituras y verificación.

### 9.2 Integración

Cubren:

- workflow mensual con fixtures controlados;
- días de 25 horas;
- ejecución completa;
- corrida inmutable, batch secuencial y reanudación sin recálculo;
- catálogo, aliases, validación, publicación y packages mensual/de rango;
- compatibilidad Windows/Linux.

### 9.3 Golden

Fuente:

```text
tests/golden/2026S1/expected_totals.json
```

Protege horas, energía equivalente y DVC de enero–junio de 2026. El golden solo cambia por una corrección formalmente aprobada.

### 9.4 Excel opcional

Las pruebas `excel_com` requieren Windows y Microsoft Excel. Comparan el motor Python con el control histórico; no intervienen en el cálculo productivo.

## 10. Cobertura

Puertas:

```text
cobertura global ≥ 80 %
cobertura del dominio ≥ 90 %
```

Comando:

```bat
uv run --locked python -m tools.ci.run_coverage_gate ^
  --output-dir _ci\coverage ^
  --global-min 80 ^
  --domain-min 90
```

La cobertura se mide con branches. Los módulos históricos excluidos no cuentan como justificación para reducir las puertas del núcleo nuevo.

## 11. Calidad estática

```bat
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked mypy --platform linux
uv run --locked mypy --platform win32
```

Se exige:

- lint y formato limpios;
- Mypy estricto en núcleo, aplicación, infraestructura, herramientas y tests;
- tipado compatible con ambos targets;
- ausencia de imports, ramas o tipos ambiguos.

## 12. Documentación

```bat
uv run --locked python tools\docs\check_documentation.py
```

El gate comprueba:

- estructura documental canónica;
- eliminación de documentos obsoletos;
- links relativos válidos;
- un H1 por documento;
- README breve;
- límite de volumen documental;
- ausencia de referencias a fases internas en documentos permanentes;
- inclusión de gobernanza en el source distribution.

## 13. Rendimiento

### 13.1 CI sintético

CI ejecuta pequeños benchmarks para detectar degradaciones severas. Son una alarma, no una medición autoritativa del notebook operacional.

```bat
uv run --locked pytest -q -m performance
uv run --locked python -m tools.ci.run_smoke_benchmarks
```

### 13.2 Presupuestos absolutos

Fuente:

```text
config/performance/budgets.toml
```

Incluye throughput mínimo y máximos de duración por etapa/workflow. Una corrida que incumple un gate requerido no se publica.

### 13.3 Comparación formal

Para una release mayor:

- misma máquina;
- mismos inputs;
- mismo período y configuración;
- tres ejecuciones cold y tres warm;
- mediana y dispersión;
- core y total inmutable;
- etapas críticas;
- peak RSS;
- paridad económica.

La comparación `v0.3.1 → v0.4.0` exige ratios de mediana `≤ 1.0` y ninguna regresión crítica por etapa.

## 14. CI

Workflow principal:

```text
.github/workflows/ci.yml
```

Jobs obligatorios:

| Job | Alcance |
|---|---|
| Calidad estática y contratos | Ruff, Mypy, configuración, schemas y docs |
| Núcleo Ubuntu | suite multiplataforma |
| Núcleo Windows | suite multiplataforma |
| Cobertura | puertas global/domain |
| Rendimiento sintético | pytest y benchmarks pequeños |
| Build/install Ubuntu | sdist, wheel y smoke install |
| Build/install Windows | sdist, wheel y smoke install |
| `CI · gate` | consolida todos los jobs |

Existe además un workflow opcional para Excel COM.

## 15. Pull Requests

No se hace merge hasta que:

1. el PR apunte a `dev` o `main` según la política;
2. todos los checks correspondan al último SHA;
3. `CI · gate = Success`;
4. CODEOWNERS haya revisado las áreas críticas;
5. los cambios metodológicos incluyan evidencia;
6. no existan outputs, raw o secretos en el diff.

En repositorios donde el plan GitHub no permita protección de ramas, el gate se aplica manualmente y se registra en la revisión.

## 16. Pre-commit y pre-push

```bat
uv run --locked pre-commit run --all-files
uv run --locked pre-commit run --hook-stage pre-push --all-files
```

`pre-push` incluye la cobertura completa y puede tardar. Un fallo intermitente debe estabilizarse en el test; no se reintenta hasta obtener “verde por casualidad”.

## 17. Build e instalación limpia

```bat
uv run --locked python -m build
uv run --locked python -m tools.ci.smoke_install ^
  --dist-dir dist ^
  --venv-dir _ci\smoke-venv ^
  --evidence-dir _ci\smoke-install ^
  --python-version 3.12
```

El smoke install verifica el wheel en un entorno vacío y ejecuta el CLI instalado.

## 18. Publicación y paquete

Antes de publicar:

- cálculo `COMPLETED`, completo y sellado;
- `EconomicValidationRecord` PASS;
- evaluación vigente de performance PASS;
- `PublicationEligibilityDecision` ELIGIBLE;
- Git limpio, inputs inmovilizados y verificación post-sellado PASS.

Antes de distribuir el paquete:

- publicación vigente;
- empaquetador Git limpio;
- ZIP determinista;
- manifest y checksums válidos;
- sin rutas locales, raw, `.git`, `.venv`, legacy ni archivos inesperados;
- sidecar SHA-256 coincidente.

## 19. Evidencia mínima de aceptación

- commit/tag;
- `run_id`;
- `validation_report`;
- `verification_report`;
- manifest de corrida y publicación;
- resultados golden/paridad;
- salida de CI;
- package manifest;
- SHA-256 del ZIP;
- revisión visual del Excel;
- aprobación institucional cuando corresponda.

## 20. Regla de decisión

No se omite, silencia ni relaja un control para completar una publicación. Si un gate falla:

1. detener el flujo;
2. identificar si es dato, metodología, implementación, entorno o test;
3. corregir la causa;
4. ejecutar nuevamente los controles afectados;
5. repetir la evidencia económica cuando el runtime haya cambiado.

## Gate de aceptación `v0.5.0`

La aceptación agrega pruebas de inventario/importación, raíz operacional portable, paridad CLI/GUI, historial inmutable, recálculo de julio, comparación entre corridas, rango/reanudación, build Windows verificable, Microsoft Defender, SBOM, provenance, soporte opcional de Authenticode y smoke sin entorno de desarrollo. Los controles económicos 2026S1 permanecen sin cambios.
