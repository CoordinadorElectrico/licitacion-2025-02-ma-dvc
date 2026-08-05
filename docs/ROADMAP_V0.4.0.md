# Hoja de ruta de la versión 0.4.0

## Licitación 2025/02 — MA y DVC

**Estado:** planificación aprobada para implementación incremental  
**Versión base:** `v0.3.0`  
**Versión objetivo:** `v0.4.0`  
**Responsable técnico principal:** Álvaro Arteaga  
**Organización:** Coordinador Eléctrico Nacional

---

## 1. Propósito

La versión `v0.4.0` profesionalizará integralmente el desarrollo sin modificar la metodología económica aprobada ni los resultados oficiales ya obtenidos para enero–junio de 2026.

El objetivo es convertir el motor actual en una aplicación institucional:

- instalable;
- reproducible;
- auditable;
- operable por terceros;
- verificable mediante pruebas automáticas;
- publicable mediante paquetes oficiales;
- independiente de conocimiento tácito del desarrollador;
- preparada para revisión por CNE, empresas coordinadas y auditores externos.

---

## 2. Principios no negociables

1. **Paridad económica:** toda refactorización debe reproducir el baseline validado de enero–junio de 2026 dentro de tolerancias explícitas.
2. **Una fuente de verdad:** parámetros contractuales y reglas de negocio no deben duplicarse entre código, JSON, Excel y documentación.
3. **Cálculo determinístico:** los mismos insumos y configuración deben producir los mismos resultados numéricos.
4. **Excel como reporte:** el núcleo económico debe quedar en Python; Excel no será la fuente de verdad del cálculo.
5. **Trazabilidad completa:** cada ejecución debe registrar versión, commit, insumos, hashes, parámetros, salidas y controles.
6. **Fallo seguro:** una validación crítica debe impedir la publicación de resultados incompletos o inconsistentes.
7. **Compatibilidad controlada:** cualquier cambio de esquema debe quedar versionado y documentado.
8. **Separación institucional:** código, insumos, resultados y entregables externos tendrán ciclos de vida y políticas diferenciadas.
9. **Legibilidad profesional:** nombres, unidades, signos y semántica deberán ser inequívocos.
10. **Operación por terceros:** una persona competente ajena al desarrollo debe poder ejecutar el proceso con una guía y un único comando principal.

---

## 3. Política para componentes históricos

La metodología horaria inicial fue reemplazada por la metodología productiva quinceminutal. En `v0.4.0` no debe aparecer como alternativa operativa ni como configuración productiva.

### Estado durante la transición

- Los scripts históricos no se modifican durante la Fase 0.
- El tag `v0.1.0` y el historial Git conservan íntegramente la implementación original.
- La comparación histórica se considera evidencia de migración, no control productivo mensual.

### Estado objetivo de `v0.4.0`

- Eliminar los scripts históricos del directorio productivo `steps/`.
- Retirar las secciones `legacy` y `comparison` de la configuración operativa.
- Eliminar referencias legacy de la guía mensual y del CLI.
- Conservar una síntesis en `docs/HISTORIAL_METODOLOGICO.md`.
- Si se requiere mantener la herramienta de migración, ubicarla en `tools/historical/v0_1_to_v0_3/`, claramente marcada como no productiva y excluida del paquete instalable.
- No exponer comandos legacy en `ma-dvc`.

La decisión definitiva se formalizará mediante un ADR durante la Fase 1.

---

## 4. Baseline económico de referencia

La referencia validada internamente corresponde a enero–junio de 2026 y se registra en:

```text
tests/golden/2026S1/expected_totals.json
```

Debe contener:

- horas operacionales por período;
- intervalos quinceminutales por zona;
- precio de energía indexado;
- energía equivalente Z2, Z3 y total;
- DVC Z2, Z3 y total;
- acumulado semestral;
- tolerancias numéricas;
- hashes SHA-256 de insumos de referencia;
- hashes de artefactos aprobados usados como evidencia.

Toda fase que altere cálculo, lectura, transformación, esquema o escritura deberá ejecutar la regresión contra este baseline.

---

## 5. Fases de implementación

### Fase 0 — Regularización y congelamiento del baseline

**Objetivo:** comenzar `v0.4.0` desde una base limpia, trazable y aprobada.

- [ ] Mover entregables externos fuera del repositorio.
- [ ] Agregar `_entrega_cne/` a `.gitignore`.
- [ ] Versionar pérdidas zonales definitivas de 2026.
- [ ] Versionar plantilla MA e índices actualizados.
- [ ] Alinear metadatos de versión de mantenimiento.
- [ ] Registrar autoría y mantenimiento.
- [ ] Crear esta hoja de ruta.
- [ ] Crear baseline `2026S1`.
- [ ] Fusionar cambios y sincronizar `main`/`dev`.
- [ ] Etiquetar el cierre de mantenimiento como `v0.3.1`.

**Criterio de salida:** `main` y `dev` sincronizadas, working tree limpio y baseline técnico validado versionado.

### Fase 1 — Especificación formal y ADR

- [ ] Crear `docs/ESPECIFICACION_METODOLOGICA.md`.
- [ ] Crear `docs/CONTRATO_DATOS.md`.
- [ ] Formalizar unidades, signos, bordes, tolerancias y redondeos.
- [ ] Crear ADR de motor Python, calendario operacional, binarios, esquemas, corridas inmutables y componentes históricos.

### Fase 2 — Empaquetado Python profesional

- [ ] Modernizar `pyproject.toml`.
- [ ] Incorporar `build-system`, dependencias y extras.
- [ ] Crear entry point `ma-dvc`.
- [ ] Incorporar lockfile y pre-commit.
- [ ] Generar wheel instalable y smoke test.

### Fase 3 — Fundaciones compartidas

- [ ] Centralizar período, calendario, rutas, CSV, hashing, logging y errores.
- [ ] Eliminar duplicación transversal.
- [ ] Integrar efectivamente una sola implementación de calendario operacional.

### Fase 4 — Configuración contractual tipada

- [ ] Crear contrato tipado de la Licitación 2025/02.
- [ ] Derivar todos los umbrales desde PMMe.
- [ ] Estructurar CPI y referencias por vigencia.
- [ ] Seleccionar modulación mediante vigencia del decreto.

### Fase 5 — Motor de precio y MA en Python

- [ ] Calcular `Index_2(0)` e `Index_2(m)` en Python.
- [ ] Exigir seis CPI válidos.
- [ ] Calcular `PrecioEnergía`, `PCi` y `MAi` con semántica explícita.
- [ ] Corregir el umbral superior a `146,3224`.
- [ ] Implementar las cinco bandas regulatorias exactas.
- [ ] Mantener Excel como reporte/control opcional.

### Fase 6 — Esquemas canónicos versionados

- [ ] Definir modelos para MA, retiros, energía equivalente, DVC 15min y DVC horaria.
- [ ] Unificar nombres `snake_case`, unidades y zonas.
- [ ] Incorporar `schema_version`.
- [ ] Definir exportación de compatibilidad si fuese necesaria.

### Fase 7 — Modularización del DVC

- [ ] Separar asignación, referenciación, pérdidas, modulación, energía y DVC.
- [ ] Centralizar signos y conversiones.
- [ ] Incorporar escritura atómica.
- [ ] Reducir funciones monolíticas.

### Fase 8 — CLI y orquestador mensual

- [ ] Implementar `ma-dvc version`, `doctor`, `plan`, `run`, `validate`, `inspect` y `publish`.
- [ ] Ejecutar el período completo con un comando.
- [ ] Incorporar `--dry-run`, `--from`, `--to`, `--resume` y `--force`.
- [ ] Mostrar progreso, métricas y errores accionables.

### Fase 9 — Corridas inmutables y reproducibilidad

- [ ] Crear `run_id` único.
- [ ] Evitar sobreescritura silenciosa.
- [ ] Registrar hashes de insumos y salidas.
- [ ] Registrar versión, commit, entorno y duración.
- [ ] Implementar estados de corrida y publicación.

### Fase 10 — Controles formales

- [ ] Validar insumos y schemas.
- [ ] Conciliar precio, MA, energía y DVC.
- [ ] Validar calendario operacional.
- [ ] Producir estados `PASS`, `WARNING` y `FAIL`.
- [ ] Impedir publicación ante fallas críticas.

### Fase 11 — Pruebas y CI

- [ ] Pruebas unitarias del dominio.
- [ ] Pruebas de integración de mes normal y día de 25 horas.
- [ ] Regresión golden enero–junio.
- [ ] Ruff, mypy, pytest, coverage, build y smoke install.
- [ ] CI en Windows y Linux para el núcleo Python.

### Fase 12 — Rendimiento

- [ ] Crear benchmarks reproducibles.
- [ ] Medir tiempo, memoria y filas por segundo.
- [ ] Optimizar solo cuellos demostrados.
- [ ] Evaluar Polars/Parquet/DuckDB únicamente con evidencia.

### Fase 13 — Reportes y paquetes oficiales

- [ ] Rediseñar Excel desde resultados calculados.
- [ ] Incorporar portada, parámetros, controles y manifiesto.
- [ ] Generar paquetes por audiencia.
- [ ] Incorporar checksums, wheel, lockfile y guía de replicación.

### Fase 14 — Documentación y gobernanza

- [ ] Simplificar README.
- [ ] Crear guías de operador, replicabilidad y publicación.
- [ ] Incorporar `CHANGELOG.md`, `SECURITY.md`, `CONTRIBUTING.md`, `NOTICE.md` y `CODEOWNERS`.
- [ ] Formalizar autoría, mantenimiento y titularidad institucional.
- [ ] Resolver licencia o condiciones de uso antes de publicación externa.

### Fase 15 — UAT y release

- [ ] Instalar wheel en entorno limpio.
- [ ] Ejecutar enero–junio desde cero.
- [ ] Verificar paridad con baseline.
- [ ] Ejecutar UAT con una segunda persona.
- [ ] Generar y verificar paquetes oficiales.
- [ ] Fusionar `dev` a `main`.
- [ ] Crear tag y release `v0.4.0`.

---

## 6. Estrategia de ramas y PR

Ramas previstas:

```text
feat/040-fundaciones
feat/040-motor-ma
feat/040-esquemas-dvc
feat/040-cli-orquestador
test/040-regresion-calidad
feat/040-publicacion
docs/040-replicabilidad
```

Reglas:

- PR pequeños y verificables hacia `dev`.
- Merge commit para preservar historia de integración.
- `dev` debe pasar controles antes del PR hacia `main`.
- Ningún PR puede modificar resultados económicos sin una explicación y una actualización aprobada del baseline.
- El baseline no se actualiza para “hacer pasar” una prueba; cualquier cambio requiere dictamen técnico.

---

## 7. Criterios de aceptación de `v0.4.0`

- [ ] CLI instalable y documentado.
- [ ] Un solo comando ejecuta un período completo.
- [ ] El núcleo de cálculo no requiere Excel.
- [ ] Paridad enero–junio dentro de tolerancias.
- [ ] `PCi`, `PrecioEnergía` y `MAi` inequívocos.
- [ ] Ventana CPI completa obligatoria.
- [ ] Parámetros contractuales centralizados.
- [ ] Schemas versionados.
- [ ] Manifests con SHA-256.
- [ ] Corridas oficiales inmutables.
- [ ] Suite de pruebas y CI aprobadas.
- [ ] Wheel, lockfile y paquete de replicación disponibles.
- [ ] Segunda persona reproduce resultados sin conocimiento tácito.
- [ ] Documentación y condiciones de distribución aprobadas institucionalmente.

---

## 8. Registro de avance

| Fase | Estado | Rama/PR | Fecha | Observaciones |
|---|---|---|---|---|
| 0 | Pendiente |  |  |  |
| 1 | Pendiente |  |  |  |
| 2 | Pendiente |  |  |  |
| 3 | Pendiente |  |  |  |
| 4 | Pendiente |  |  |  |
| 5 | Pendiente |  |  |  |
| 6 | Pendiente |  |  |  |
| 7 | Pendiente |  |  |  |
| 8 | Pendiente |  |  |  |
| 9 | Pendiente |  |  |  |
| 10 | Pendiente |  |  |  |
| 11 | Pendiente |  |  |  |
| 12 | Pendiente |  |  |  |
| 13 | Pendiente |  |  |  |
| 14 | Pendiente |  |  |  |
| 15 | Pendiente |  |  |  |
