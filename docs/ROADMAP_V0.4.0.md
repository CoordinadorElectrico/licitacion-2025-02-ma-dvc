# Hoja de ruta de la versión 0.4.0

## Licitación 2025/02 — MA y DVC

**Estado:** Fases 0 a 8 completadas
**Versión base estable:** `v0.3.1`
**Versión objetivo:** `v0.4.0`
**Responsable técnico principal:** Álvaro Arteaga
**Organización:** Coordinador Eléctrico Nacional

---

## 1. Propósito

La versión `v0.4.0` profesionalizará integralmente el desarrollo sin modificar la metodología económica aceptada ni los resultados de referencia de enero–junio de 2026.

El objetivo es convertir el motor actual en una aplicación institucional:

- instalable;
- reproducible;
- auditable;
- operable por terceros;
- verificable mediante pruebas automáticas;
- publicable mediante paquetes oficiales;
- independiente del conocimiento tácito del desarrollador;
- preparada para revisión por CNE, empresas coordinadas y auditores externos.

---

## 2. Principios no negociables

1. **Paridad económica:** toda refactorización debe reproducir el baseline 2026S1 dentro de tolerancias explícitas.
2. **Una fuente de verdad:** parámetros y reglas no se duplican entre código, configuración, Excel y documentación.
3. **Cálculo determinístico:** los mismos insumos y configuración producen los mismos resultados.
4. **Excel como reporte:** el núcleo económico queda en Python.
5. **Trazabilidad completa:** cada ejecución registra versión, commit, hashes, parámetros, salidas y controles.
6. **Fallo seguro:** una validación crítica impide publicar.
7. **Compatibilidad controlada:** los cambios de esquema son versionados.
8. **Separación institucional:** código, insumos, corridas y entregables tienen políticas diferentes.
9. **Semántica inequívoca:** nombres, unidades y signos son explícitos.
10. **Operación por terceros:** el período completo se ejecuta con un comando principal y documentación suficiente.

---

## 3. Especificaciones y decisiones aprobadas

La Fase 1 establece estas referencias obligatorias:

```text
docs/ESPECIFICACION_METODOLOGICA.md
docs/CONTRATO_DATOS.md
```

Y las decisiones:

```text
docs/adr/0001-motor-calculo-python.md
docs/adr/0002-calendario-operacional.md
docs/adr/0003-politica-insumos-binarios.md
docs/adr/0004-esquemas-salida-versionados.md
docs/adr/0005-ejecuciones-inmutables.md
docs/adr/0006-politica-compatibilidad.md
```

Toda implementación posterior deberá ser coherente con estos documentos o modificar formalmente la decisión correspondiente.

---

## 4. Política para componentes históricos

La metodología horaria anterior no aparecerá como alternativa operativa en `v0.4.0`.

Decisión adoptada en ADR 0006:

- retirar scripts históricos del árbol productivo;
- preservar su código mediante tags e historial Git;
- retirar secciones legacy de configuración productiva;
- no exponer comandos legacy en el CLI;
- conservar, si fuese necesario, herramientas históricas bajo `tools/historical/`, fuera del wheel;
- utilizar el golden baseline correcto como control de regresión.

---

## 5. Baseline económico de referencia

La referencia aceptada internamente corresponde a enero–junio de 2026:

```text
tests/golden/2026S1/expected_totals.json
```

Contiene:

- horas operacionales;
- intervalos por zona;
- precio de energía indexado;
- energía equivalente Z2, Z3 y total;
- DVC Z2, Z3 y total;
- acumulado semestral;
- tolerancias;
- hashes de referencia.

El baseline no se actualiza para hacer pasar una prueba.

---

## 6. Fases de implementación

### Fase 0 — Regularización y congelamiento del baseline

**Estado:** completada.

- [x] Mover entregables externos fuera del repositorio.
- [x] Excluir `_entrega_cne/`.
- [x] Versionar pérdidas zonales definitivas.
- [x] Versionar plantilla e índices actualizados.
- [x] Alinear versión de mantenimiento a `v0.3.1`.
- [x] Registrar autoría y mantenimiento.
- [x] Crear hoja de ruta.
- [x] Crear baseline 2026S1.
- [x] Sincronizar `main` y `dev`.
- [x] Etiquetar `v0.3.1`.

**Criterio de salida:** base limpia y baseline versionado.

### Fase 1 — Especificación formal y decisiones de arquitectura

**Estado:** completada mediante documentación y ADR.

- [x] Crear especificación metodológica.
- [x] Crear contrato de datos canónico.
- [x] Definir PrecioEnergía, PCi, MAi, energías y DVC.
- [x] Formalizar unidades, signos, bordes, tolerancias y redondeos.
- [x] Formalizar motor Python.
- [x] Formalizar calendario operacional.
- [x] Formalizar política de binarios.
- [x] Formalizar schemas versionados.
- [x] Formalizar corridas inmutables.
- [x] Formalizar compatibilidad y componentes históricos.

**Criterio de salida:** decisiones aceptadas y disponibles como referencia obligatoria para código y pruebas.

### Fase 2 — Empaquetado Python profesional

**Estado:** completada.

- [x] Modernizar `pyproject.toml`.
- [x] Incorporar `build-system`, dependencias y extras.
- [x] Crear entry point `ma-dvc`.
- [x] Incorporar lockfile y pre-commit.
- [x] Generar wheel instalable y smoke test.

**Criterio de salida:** paquete instalable, CLI `0.4.0-dev`, build y pruebas en entornos limpios.

### Fase 3 — Fundaciones compartidas

**Estado:** completada.

- [x] Centralizar período, calendario, unidades, errores y contexto de ejecución.
- [x] Centralizar configuración, rutas, CSV, hashing y logging.
- [x] Migrar los módulos productivos a las fundaciones compartidas.
- [x] Eliminar redefiniciones transversales del flujo productivo.
- [x] Trasladar calendario operacional a `domain/calendar.py`.
- [x] Mantener un shim temporal de compatibilidad en `utils/`.
- [x] Incorporar pruebas unitarias y controles arquitectónicos.

**Criterio de salida:** una sola implementación por concepto transversal en el flujo productivo, 62 pruebas aprobadas y cobertura de las fundaciones superior al 90%.

### Fase 4 — Configuración contractual tipada

**Estado:** completada.

- [x] Crear contrato tipado de la Licitación 2025/02.
- [x] Derivar umbrales desde PMMe y multiplicadores.
- [x] Estructurar CPI con trazabilidad y SHA-256.
- [x] Registrar modulación por vigencia de decreto.
- [x] Derivar perfiles mensuales desde excepciones del calendario.
- [x] Generar JSON Schema desde modelos Pydantic.
- [x] Incorporar `ma-dvc config check`.
- [x] Retirar targets, PMMe, umbrales, puntos de oferta y modulación mensual hardcodeados del flujo productivo.

**Criterio de salida:** configuración validada, referencias íntegras y ningún parámetro contractual crítico duplicado en scripts o gráficos.

### Fase 5 — Motor de precio y MA en Python

**Estado:** completada.

- [x] Calcular `Index_2(0)` e `Index_2(m)` en Python puro.
- [x] Exigir seis CPI válidos y rechazar ventanas incompletas.
- [x] Calcular `PrecioEnergía`, `PCi` y `MAi` con `Decimal`.
- [x] Corregir el límite superior a `146,3224`.
- [x] Implementar las cinco bandas regulatorias exactas y sus bordes.
- [x] Incorporar campos canónicos de precio, PCi y MAi.
- [x] Generar el reporte Excel desde resultados calculados en Python.
- [x] Incorporar control opcional `ma-dvc validate excel-ma`.
- [x] Validar paridad de enero a junio de 2026.

**Criterio de salida:** cálculo MA independiente de Excel, paridad 2026S1 y esquema semántico inequívoco.

### Fase 6 — Esquemas canónicos versionados

**Estado:** completada.

- [x] Implementar `MAIntervalV2`.
- [x] Implementar `RetiroAsignadoIntervalV2`.
- [x] Implementar `EnergiaPuntoCompraIntervalV2`.
- [x] Implementar `DVCIntervalV2`.
- [x] Implementar `DVCHourV2`.
- [x] Unificar nombres `snake_case`, unidades y zonas `Z2`/`Z3`.
- [x] Incorporar `schema_version` y `artifact_type` en cada fila.
- [x] Exigir encabezados exactos y escritura atómica.
- [x] Generar cinco JSON Schema desde Pydantic.
- [x] Migrar las fronteras productivas a `v2`.
- [x] Incorporar `ma-dvc export PERIODO --schema v0.3`.
- [x] Documentar que la compatibilidad cambia representación y no metodología.

**Criterio de salida:** cinco schemas canónicos ejecutables, artefactos productivos `v2`, exportación histórica explícita y pruebas de frontera aprobadas.

### Fase 7 — Modularización del DVC

**Estado:** completada.

- [x] Separar asignación, referenciación, pérdidas, modulación, energía y DVC.
- [x] Centralizar signo, unidad y fórmula de energía equivalente.
- [x] Componer las reglas mediante un servicio de aplicación.
- [x] Integrar el motor modular en las fronteras productivas.
- [x] Incorporar escritura atómica en artefactos, JSON y workbooks modificados.
- [x] Validar paridad DVC contra resultados aprobados.
- [x] Aislar los componentes horarios históricos fuera del producto distribuible.
- [x] Reducir documentación redundante de la metodología descartada.

**Criterio de salida:** motor DVC determinístico y testeable, paridad económica preservada y componentes históricos fuera del flujo productivo.

### Fase 8 — CLI y orquestador mensual

**Estado:** completada.

- [x] Incorporar catálogo y selector explícito de perfiles contractuales.
- [x] Implementar `ma-dvc plan` y `ma-dvc run`.
- [x] Construir el grafo mensual completo con dependencias.
- [x] Ejecutar un período completo con un comando.
- [x] Incorporar `--dry-run`, `--from`, `--to`, `--resume` y `--force`.
- [x] Incorporar salida humana y JSON.
- [x] Documentar códigos de salida.
- [x] Mostrar progreso y duración por etapa.
- [x] Detectar caché mediante hashes de entradas, comandos y salidas.
- [x] Detener la corrida ante preflight, ejecución o controles fallidos.
- [x] Eliminar la regresión crítica de rendimiento de las fronteras voluminosas.
- [x] Incorporar streaming posicional, rutas precompiladas y benchmarks ejecutables.

`doctor`, corridas inmutables, verificación y publicación se incorporan en Fase 9. `inspect` y los
controles formales ampliados corresponden a Fase 10.

### Fase 9 — Corridas inmutables y reproducibilidad

**Estado:** completada.

- [x] Crear un `run_id` por intento y segregar por contrato/período.
- [x] Crear carpetas exclusivamente y rechazar sobrescritura.
- [x] Inmovilizar insumos mediante content store SHA-256 deduplicado.
- [x] Materializar configuración efectiva y código fuente de la corrida.
- [x] Registrar Git, dirty state, versión, operador, host, Python y dependencias.
- [x] Registrar hashes agregados de configuración, código, plantilla, inputs y outputs.
- [x] Persistir logs por etapa, intermedios, outputs y validaciones.
- [x] Sellar `run_manifest.json` y sidecar SHA-256.
- [x] Implementar lineage y reanudación mediante una nueva corrida hija.
- [x] Implementar `ma-dvc doctor`, `runs list/show`, `verify` y `publish`.
- [x] Separar estado `VALIDATED` de la publicación inmutable `PUBLISHED`.
- [x] Incorporar presupuestos absolutos de rendimiento como gate de publicación.
- [x] Generar JSON Schema para corrida, publicación y verificación.

**Criterio de salida:** cada intento es autónomo, verificable y no sobrescribible; solo una corrida
completa, limpia, inmovilizada y aprobada puede publicarse.

### Fase 10 — Controles formales

**Estado:** implementación y validación real completadas; publicación real pendiente.

- [x] Modelar licitaciones y capacidades parametrizables.
- [x] Incorporar capability gate entre licitación, contrato y runtime Z2/Z3.
- [x] Definir política, tolerancias y schemas de validación.
- [x] Generar `validation_report.json`, `.csv` y `.xlsx`.
- [x] Ampliar validaciones de insumos, precio/MA, energía, calendario y DVC.
- [x] Integrar performance gate y medición del propio framework de controles.
- [x] Separar elegibilidad pre-sellado de verificación criptográfica post-sellado.
- [x] Bloquear `VALIDATED` y `PUBLISHED` ante fallas formales o de integridad.
- [x] Implementar exportación inmutable y verificable `v2 → v0.3` por `run_id`.
- [x] Ejecutar una corrida inmutable end-to-end real sobre junio de 2026.
- [x] Confirmar `PASS` formal, performance e integridad sobre la corrida real.
- [ ] Verificar la exportación real `v2 → v0.3` y publicar junio.

### Fase 11 — Pruebas y CI

**Estado:** implementación completada; aceptación en GitHub pendiente del primer `CI · gate` verde.

- [x] Completar cobertura unitarias/integración/golden 2026S1.
- [x] Ejecutar Ruff, mypy, pytest, coverage, build y smoke install en CI.
- [x] Incorporar CI Windows/Linux para el núcleo.
- [x] Incorporar benchmarks sintéticos pequeños para detectar regresiones de órdenes de magnitud.
- [x] Declarar los benchmarks de runners compartidos como no autoritativos.
- [x] Verificar configuración, schemas y manifests de corridas en cada PR.
- [x] Separar la prueba opcional Excel COM en un workflow manual sobre runner propio.
- [x] Definir el check estable `CI · gate` y la política manual de merge para el plan privado actual.
- [ ] Confirmar el primer `CI · gate` verde con Python 3.12 en GitHub.
- [ ] Activar `CI · gate` como required status check cuando el plan del repositorio lo habilite
      (dependencia externa; no bloquea el cierre técnico de la fase).
- [ ] Resolver mediante gobernanza las tres derivas textuales de contenido detectadas en 2026S1.

**Criterio de salida técnico:** calidad estática, suite multiplataforma, cobertura global `>= 80 %`,
dominio `>= 90 %`, golden 2026S1, benchmarks no autoritativos, build y smoke install consolidados
por `CI · gate`, con prohibición operativa de merge cuando el gate no esté verde.

### Fase 12 — Rendimiento y comparación v0.3/v0.4

- [ ] Ejecutar comparación formal en la misma máquina y con los mismos insumos.
- [ ] Medir tres corridas frías y tres calientes por versión.
- [ ] Comparar workflow central y duración total con snapshot/sellado.
- [ ] Exigir `duración v0.4 / duración v0.3 <= 1,0`.
- [ ] Rechazar regresiones en cualquier etapa crítica.
- [ ] Medir memoria, espacio, filas por segundo y costo de reproducibilidad.
- [ ] Optimizar únicamente cuellos demostrados y evaluar tecnologías adicionales con evidencia.

### Fase 13 — Reportes y paquetes oficiales

- [ ] Rediseñar Excel desde resultados calculados.
- [ ] Incorporar parámetros, controles y manifest.
- [ ] Generar paquetes por audiencia.
- [ ] Incorporar checksums, wheel, lockfile y guía.

### Fase 14 — Documentación y gobernanza

- [ ] Simplificar README.
- [ ] Crear guías de operador, replicabilidad y publicación.
- [ ] Incorporar `CHANGELOG`, `SECURITY`, `CONTRIBUTING`, `NOTICE` y `CODEOWNERS`.
- [ ] Formalizar condiciones de distribución.

### Fase 15 — UAT y release

- [ ] Instalar wheel en entorno limpio.
- [ ] Ejecutar enero–junio desde cero.
- [ ] Verificar paridad.
- [ ] Ejecutar UAT con una segunda persona.
- [ ] Generar paquetes oficiales.
- [ ] Fusionar `dev` a `main`.
- [ ] Crear tag y release `v0.4.0`.

---

## 7. Estrategia de ramas y PR

Ramas previstas:

```text
docs/040-especificacion-arquitectura
feat/040-empaquetado
feat/040-fundaciones
feat/040-motor-ma-python
feat/040-esquemas-dvc
feat/040-cli-orquestador
test/040-regresion-calidad
feat/040-runs-inmutables
feat/040-publicacion
docs/040-replicabilidad
```

Reglas:

- PR pequeños hacia `dev`;
- merge commit para preservar historia;
- `main` permanece estable hasta el release;
- ningún PR modifica resultados sin explicación y aprobación;
- el baseline se modifica solo mediante PR específico;
- las decisiones arquitectónicas se cambian mediante ADR.

---

## 8. Criterios de aceptación de `v0.4.0`

- [ ] CLI instalable y documentado.
- [ ] Un comando ejecuta el período completo.
- [ ] El núcleo no requiere Excel.
- [ ] Paridad 2026S1 dentro de tolerancias.
- [ ] `PCi`, `PrecioEnergía` y `MAi` inequívocos.
- [ ] Ventana CPI completa obligatoria.
- [ ] Parámetros centralizados.
- [ ] Schemas versionados.
- [ ] Manifests con SHA-256.
- [x] Corridas inmutables.
- [ ] v0.4 no más lenta que v0.3 bajo protocolo controlado.
- [ ] Suite de pruebas y CI aprobadas.
- [ ] Wheel, lockfile y paquete de replicación.
- [ ] Segunda persona reproduce el proceso.
- [ ] Condiciones de distribución aprobadas institucionalmente.

---

## 9. Registro de avance

| Fase | Estado | Rama/PR | Fecha | Observaciones |
|---|---|---|---|---|
| 0 | Completada | mantenimiento `v0.3.1` | 2026-08-05 | baseline y repositorio regularizados |
| 1 | Completada | `docs/040-especificacion-arquitectura` | 2026-08-05 | especificación, contrato y seis ADR |
| 2 | Completada | `feat/040-empaquetado` | 2026-08-05 | empaquetado, CLI base, build y calidad inicial |
| 3 | Completada | `feat/040-fundaciones` | 2026-08-05 | fundaciones compartidas, migración productiva y pruebas |
| 4 | Completada | `feat/040-configuracion-contractual` | 2026-08-06 | contrato tipado, CPI, calendario y modulación por vigencia |
| 5 | Completada | `feat/040-motor-ma-python` | 2026-08-06 | PrecioEnergía, PCi y MAi en Python puro |
| 6 | Completada | `feat/040-esquemas-datos` | 2026-08-06 | cinco schemas productivos v2 y exportador v0.3 |
| 7 | Completada | `feat/040-motor-dvc` | 2026-08-06 | dominio DVC modular, paridad y aislamiento histórico |
| 8 | Completada | `feat/040-cli-orquestador` | 2026-08-07 | selector contractual, orquestador, hot paths rápidos y corrida completa |
| 9 | Completada | `feat/040-runs-inmutables` | 2026-08-07 | run_id, snapshots, manifests, verify, publish, doctor y performance gates |
| 10 | En cierre | `feat/040-controles-formales` | 2026-08-08 | corrida real junio PASS y publicable; falta verificar exportación/publicación real |
| 11 | En aceptación | `test/040-regresion-calidad` | 2026-08-08 | CI Linux/Windows, cobertura, golden, benchmarks, build y smoke install implementados; falta primer gate remoto verde; enforcement automático depende del plan |
| 12 | Pendiente |  |  |  |
| 13 | Pendiente |  |  |  |
| 14 | Pendiente |  |  |  |
| 15 | Pendiente |  |  |  |
