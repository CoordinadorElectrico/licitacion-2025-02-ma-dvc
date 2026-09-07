# UAT y publicación de releases

## Política de aceptación

La versión final se publica desde un tag anotado y un commit de `main` con CI aprobado. El artefacto del tag debe superar integridad, provenance, Microsoft Defender y smoke autocontenido. Authenticode es opcional si no hay credenciales institucionales; no se fabrica una firma para satisfacer un control.

## Matriz por versión

| Versión | Criterio económico | Evidencia |
|---|---|---|
| v0.5.0 | Conservación del baseline 2026S1, paridad GUI/CLI y rango enero–julio | UAT histórico ya versionado |
| v0.5.1 | Nuevo redondeo aplicado, histórico preservado con su perfil y delta MA/DVC explicado | Controles de parámetros, comparación febrero/julio y revisión Excel |

El bundle histórico `tools.uat.v050` no certifica v0.5.1: utiliza los totales antiguos. No modificarlo para declarar igualdad artificial entre metodologías distintas.

## UAT de v0.5.1

Use un workspace externo y separado del operacional. La ejecución debe ser nueva y completa, sin reanudar intermedios calculados bajo otra política.

Verifique:

1. índices y precio de febrero: `322.774`, `323.885`, `99.039`;
2. índices y precio de julio: `322.774`, `327.241`, `100.065`;
3. cinco productos PMMe: `25.822`, `43.036`, `86.072`, `129.108`, `146.322`;
4. formatos de tres decimales en `Parametros`, resumen, MA y copia de `Precio`;
5. nota limitada a estos parámetros y conservación de precisión de energía/DVC;
6. equivalencia de contenido del template tras cambios visuales;
7. delta económico mediante `tools.uat.rounding_v051`, no mediante el comparador de igualdad v0.5.0;
8. GUI, informes, publicación y package dentro del workspace de prueba;
9. ausencia de cambios en runs y publicaciones operacionales anteriores.

La comparación técnica no autoriza republicación retroactiva. Confirme por separado alcance temporal y decisión operacional.

## Integración Git

`feat/v0.5.1-redondeo-cne` nace de `dev`. Tras pruebas y revisión se integra por PR a `dev`; luego `release/v0.5.1` se abre hacia `main`. Use merge commit con el asunto predeterminado de GitHub `Merge pull request #... from ...`.

No edite `main` directamente, no desactive hooks, no use force-push y no mueva tags publicados. Un commit nuevo invalida la correspondencia con un artefacto anterior: vuelva a verificar el artefacto del commit/tag nuevo.

La sincronización posterior `main → dev` se realiza mediante PR. Si GitHub agrega un merge commit, se exige igualdad de contenido y que el tag sea ancestro de `dev`, no igualdad artificial de SHA.

Auditoría acumulada: `uv run --locked python -m tools.git.check_authorship audit-range --base v0.4.0 --head HEAD --mode release --report _ci/authorship-release.json`.

## Portable y evidencias

El portable contiene runtime y referencias, no insumos mensuales de operación. Una instalación sin inputs puede consultar historial y fallar correctamente su preflight para una corrida nueva. No marque una ejecución nueva como aprobada sin inputs completos.

Conserve evidencia cruda fuera de Git: logs, informes, comparaciones, run IDs y capturas. Publique solamente artefactos revisados/sanitizados, sin rutas personales ni datos mensuales crudos.

El artifact de Actions envuelve el ZIP del producto. No distribuya el wrapper como aplicación. El portable definitivo debe corresponder a `v0.5.1`, no al build provisional del PR.

## Cierre de la release

Antes del tag: CI, autoría acumulada, parámetros, baseline histórico, impacto, Excel y revisión manual aprobados. Después del tag: portable, wheel/sdist, SBOM, provenance, estado de firma, UAT, notas y checksums verificados.

La GitHub Release usa el tag existente y no se marca como prerelease. La limpieza usa `git branch -d` solo sobre ramas integradas. `main` conserva el commit del tag; `dev` puede tener un merge de sincronización sin diferencia de contenido.
