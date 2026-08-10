# Contribuir al proyecto

## 1. Alcance

Las contribuciones se realizan mediante ramas y Pull Requests. No se incorporan cambios directos a `dev` o `main`.

Este repositorio no utiliza issues como requisito del flujo. El contexto, riesgo, evidencia y decisión deben quedar en el PR.

## 2. Preparación

```bat
cd /d C:\Trabajo\licitacion-2025-02-ma-dvc
git switch dev
git fetch origin --prune --tags
git pull --ff-only origin dev
git status --short
uv sync --locked --extra dev
call .venv\Scripts\activate.bat
```

El working tree debe estar limpio.

## 3. Ramas

Convención:

```text
feat/<número>-<descripción>
fix/<número>-<descripción>
perf/<número>-<descripción>
docs/<número>-<descripción>
test/<número>-<descripción>
```

Ejemplo:

```bat
git switch -c docs/043-documentacion-gobernanza
```

## 4. Reglas de cambio

- un PR, un objetivo;
- no duplicar parámetros contractuales;
- no introducir lógica económica en Excel;
- no modificar golden para hacer pasar pruebas;
- no mutar corridas o publicaciones;
- no versionar inputs mensuales o resultados;
- agregar tests para cada defecto corregido;
- actualizar documentación y schemas cuando cambie el contrato;
- crear ADR para decisiones difíciles de revertir;
- preservar compatibilidad solo mediante adaptadores explícitos.

## 5. Datos de prueba

Use fixtures sintéticos pequeños. No copie datos reales a `tests/` salvo aprobación y sanitización documentada.

Los golden versionados son evidencia técnica y requieren revisión metodológica.

## 6. Calidad local

```bat
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked mypy --platform linux
uv run --locked mypy --platform win32
uv run --locked pytest -q -m "not performance and not excel_com"
uv run --locked pytest -q -m performance
uv run --locked python -m tools.ci.run_coverage_gate --global-min 80 --domain-min 90
uv run --locked python -m tools.docs.check_documentation
uv run --locked python -m build
```

Antes de push:

```bat
uv run --locked pre-commit run --all-files
uv run --locked pre-commit run --hook-stage pre-push --all-files
```

## 7. Commits

Use mensajes en presente, específicos y sin nombres de fase cuando el cambio describe una capacidad permanente.

```text
feat: agrega ...
fix: corrige ...
perf: optimiza ...
docs: actualiza ...
test: cubre ...
ci: automatiza ...
```

No cree commits separados solo por formato cuando el cambio aún no ha sido publicado; enmiende el commit correspondiente.

## 8. Pull Request

El PR debe explicar:

- problema y objetivo;
- fuentes o decisión aplicable;
- archivos y arquitectura afectados;
- impacto económico y de schemas;
- tests ejecutados;
- evidencia de paridad;
- riesgos, migración y rollback;
- documentación actualizada.

Use la plantilla de `.github/PULL_REQUEST_TEMPLATE.md`.

## 9. Revisión

CODEOWNERS revisa áreas críticas. Cambios económicos requieren revisión metodológica; cambios de packaging/seguridad requieren revisión TI.

No se hace merge con:

```text
CI · gate distinto de Success
checks correspondientes a un SHA anterior
working tree de aceptación dirty
observaciones críticas abiertas
```

## 10. Merge

Se usa `Squash and merge` hacia `dev`, salvo decisión explícita para una rama de release.

Después del merge:

```bat
git switch dev
git fetch origin --prune
git pull --ff-only origin dev
git branch -D <rama>
```

Espere también CI verde sobre el commit de `dev`.

## 11. Release

`main`, tags y releases se gestionan mediante el protocolo de UAT/release. Un contributor no crea un tag oficial sin aprobación institucional.
