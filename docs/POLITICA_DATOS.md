# Política de datos — Licitación 2025/02 MA/DVC

Este documento define la política de manejo, versionamiento, trazabilidad y resguardo de datos del repositorio `licitacion-2025-02-ma-dvc`.

El principio rector es:

```text
el repositorio versiona el sistema de cálculo, no las corridas mensuales completas
````

---

## 1. Clasificación de archivos

Los archivos del proyecto se clasifican en cinco grupos.

### 1.1 Código y documentación

Se versionan.

```text
src/
config/
docs/
README.md
requirements.txt
pyproject.toml
```

### 1.2 Plantillas

Se versionan cuando son parte estable del sistema.

```text
templates/
```

### 1.3 Maestros estructurales

Se versionan si son estables y no contienen información mensual operativa pesada.

```text
inputs/master/
inputs/annual/
inputs/semester/
```

### 1.4 Insumos mensuales

No se versionan.

```text
inputs/monthly/
data/raw/
```

### 1.5 Resultados generados

No se versionan.

```text
data/staging/
data/processed/
reports/
```

---

## 2. Archivos que sí deben versionarse

Se deben versionar:

```text
src/
config/
docs/
templates/
inputs/master/
inputs/annual/
inputs/semester/
README.md
requirements.txt
pyproject.toml
.gitignore
.gitattributes
```

Ejemplos:

```text
config/calculation_methodology.json
config/calendar/exceptions.toml
config/contracts/licitacion_2025_02.toml
config/references/
config/schemas/
config/cmg_extract.json
config/dvc_extract_retiros.json
config/dvc_transform_retiros.json
config/dvc_pto_compra.json
config/dvc_report_excel.json

templates/ma/MA_Licitacion2025_02_template.xlsx

docs/ARQUITECTURA.md
docs/OPERACION_MENSUAL.md
docs/POLITICA_DATOS.md
docs/ESPECIFICACION_METODOLOGICA.md
docs/CONTRATO_DATOS.md
docs/ESQUEMAS_ARTEFACTOS.md
```

La configuración contractual, las excepciones de calendario y los registros de referencias se versionan porque definen reglas estructurales y trazabilidad del cálculo.

---

## 3. Archivos que no deben versionarse

No deben versionarse:

```text
.venv/
data/raw/
data/staging/
data/processed/
reports/
inputs/monthly/
_comparaciones/
_runs/
__pycache__/
*.pyc
~$*
*.tmp
*.log
```

Motivo:

* contienen datos mensuales;
* pueden ser pesados;
* pueden contener información operacional;
* son reproducibles a partir del sistema de cálculo;
* pueden contaminar el historial Git;
* dificultan la revisión de Pull Requests.

---

## 4. Política para `data/raw`

Ubicación:

```text
data/raw/YYYYMM/
```

Uso:

```text
data/raw/YYYYMM/cmg/
data/raw/YYYYMM/balance/
```

Estos archivos representan fuentes mensuales recibidas o formateadas para el cálculo.

No deben modificarse manualmente después de iniciar una corrida, salvo que se reemplace explícitamente el insumo por una versión corregida y se documente la causa.

No se versionan.

---

## 5. Política para `data/staging`

Ubicación:

```text
data/staging/YYYYMM/
```

Uso:

* FR normalizados.
* Factores de pérdidas mensuales extraídos.
* Referencias intermedias reutilizadas por etapas posteriores.

No se versionan.

Pueden eliminarse y regenerarse.

---

## 6. Política para `data/processed`

Ubicación:

```text
data/processed/YYYYMM/
```

Uso:

* CMg extraído por barra.
* MAi 15min.
* Retiros de licitación.
* Factores DX.
* Retiros asignados.
* Energía en punto de compra.
* Manifests técnicos.

No se versionan.

Son reproducibles a partir de:

```text
src/
config/
templates/
inputs/
data/raw/
```

---

## 7. Política para `reports`

Ubicación:

```text
reports/
```

Uso:

```text
reports/ma/YYYYMM/
reports/dvc/YYYYMM/
reports/validation/YYYYMM/
```

Contiene reportes Excel, CSV técnicos finales, resúmenes JSON y manifests.

No se versiona.

Los reportes aprobados deben resguardarse en el repositorio documental o sistema interno que corresponda, no en Git.

---

## 8. Política para `inputs/monthly`

Ubicación:

```text
inputs/monthly/YYYYMM/
```

Uso:

```text
inputs/monthly/YYYYMM/dvc/asignacion_dx/
inputs/monthly/YYYYMM/dvc/modulacion/
```

Estos archivos son insumos mensuales de operación. No se versionan.

Deben mantenerse localmente o en el repositorio documental definido por el área.

---

## 9. Política para `_comparaciones`

Ubicación:

```text
_comparaciones/
```

Uso:

```text
_comparaciones/baseline_v0.1.0/
_comparaciones/pre_v0_3/
```

Esta carpeta sirve para conservar resultados congelados de una versión anterior y comparar contra una corrida actual.

No se versiona.

La herramienta formal de comparación lee desde esta carpeta, pero sus contenidos no forman parte del repositorio Git.

---

## 10. Manifests

Cada etapa relevante debe generar un manifest.

Un manifest debe incluir:

```text
created_at_utc
methodology
inputs
outputs
schema
metrics
validations
```

Para `v0.4.0`, los manifests también deben incluir:

```text
operational_calendar
primary_interval_key
timestamp_policy
operational_hour_count
15min_interval_count
day_hour_distribution
duplicate_interval_count
missing_quarter_count
```

Los manifests no se versionan cuando son parte de una corrida mensual, pero deben conservarse junto con los reportes aprobados.

---

## 11. Calendario operacional y datos

El calendario operacional se trata como parte del sistema de cálculo y se versiona en:

```text
config/calendar/exceptions.toml
config/contracts/licitacion_2025_02.toml
config/references/
config/schemas/
```

Los campos de calendario operacional generados en salidas mensuales no se versionan, porque pertenecen a la corrida.

Ejemplos de campos generados:

```text
fecha_operacional
hora_operacional
hora_mes_operacional
cuarto_hora
intervalo_operacional
timestamp_referencia
timestamp_referencia_ambigua
```

---

## 12. Política de timestamp

Los timestamps calendario son auxiliares.

No deben usarse como identificador principal en:

```text
cruces
deduplicaciones
consolidaciones
comparaciones
```

La clave primaria productiva para intervalos 15min es:

```text
intervalo_operacional
```

La clave productiva para consolidación horaria es:

```text
fecha_operacional + hora_operacional
```

Esto evita que la hora 25 de abril se mezcle con el día siguiente y evita que septiembre sea completado con horas inexistentes.

---

## 13. Convención de codificación CSV

Convención recomendada:

```text
delimiter = ;
encoding = utf-8-sig para lectura robusta
encoding = utf-8 para escritura
```

Los scripts deben tolerar BOM y encabezados con diferencias menores de acentos, espacios y mayúsculas cuando sea razonable.

---

## 14. Convención de nombres

Identificadores:

```text
YYYYMM = 202602
YYMM = 2602
```

Uso:

```text
YYYYMM para carpetas, DVC y reportes mensuales.
YYMM para archivos CMg y reporte MA cuando corresponda.
```

---

## 15. Datos sensibles y confidencialidad

Este repositorio es de uso interno.

No deben publicarse:

* balances mensuales;
* datos operativos mensuales;
* resultados económicos mensuales no aprobados;
* reportes preliminares;
* archivos de comparación;
* logs con rutas internas o información sensible;
* credenciales;
* archivos `.env`;
* llaves privadas;
* tokens de acceso.

---

## 16. Checklist antes de commit

Antes de commitear:

```bat
git status
```

Verificar que no aparezcan:

```text
data/
reports/
inputs/monthly/
_comparaciones/
.venv/
_runs/
```

Agregar solo archivos controlados:

```bat
git add README.md
git add docs\ARQUITECTURA.md
git add docs\OPERACION_MENSUAL.md
git add docs\POLITICA_DATOS.md
git add docs\ESPECIFICACION_METODOLOGICA.md
git add docs\CONTRATO_DATOS.md
git add docs\ESQUEMAS_ARTEFACTOS.md
git add config\contracts
git add config\calendar
git add config\references
git add config\schemas
git add src\licitacion_2025_02
```

Cuando se requiera agregar un archivo puntual, preferir `git add` específico antes que agregar carpetas amplias.

---

## 17. Recuperabilidad

Una corrida mensual debe ser reproducible si se conservan:

```text
versión del repositorio
configuración usada
plantillas
insumos master/anuales/semestrales
insumos mensuales
data/raw del período
manifests de ejecución
```

El Excel final no debe ser la única fuente de auditoría.

---

## 18. Regla de oro

No subir datos mensuales ni reportes generados al repositorio.

El repositorio debe permanecer liviano, revisable y orientado al sistema de cálculo.
