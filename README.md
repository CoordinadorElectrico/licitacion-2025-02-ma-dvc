# Licitación de Suministro 2025/02 — MA y DVC

Motor Python auditable para calcular, validar, publicar y empaquetar mensualmente el **Mecanismo Especial de Ajuste de Precios (MA)** y la **Diferencia de Valorización del Contrato (DVC)** de la Licitación de Suministro 2025/02.

> Repositorio institucional del Coordinador Eléctrico Nacional. El acceso al código no reemplaza las autorizaciones aplicables a datos, resultados o distribución externa.

## Estado del producto

| Elemento | Estado |
|---|---|
| Versión estable | `0.4.0` |
| Baseline de regresión | `0.3.1` |
| Python | `3.12` |
| CLI | `ma-dvc` |
| Núcleo | Windows y Linux |
| Excel | Presentación y control opcional; no es el motor económico |
| Resultado oficial | Corrida inmutable publicada + paquete mensual verificable |

`v0.4.0` es la release estable para distribución controlada. El uso, la entrega y la redistribución permanecen sujetos a [NOTICE.md](NOTICE.md) y a las autorizaciones institucionales aplicables.

## Alcance económico

```mermaid
flowchart TD
    A[CMg 15 min] --> B[Precio de energía indexado]
    B --> C[PCi y MAi por zona e intervalo]
    D[Retiros regulados] --> E[Asignación contractual]
    E --> F[Referenciación y pérdidas]
    F --> G[Modulación y energía equivalente]
    C --> H[DVC por intervalo de 15 min]
    G --> H
    H --> I[Consolidación horaria operacional]
    I --> J[DVC mensual]
```

La regla central es **valorizar primero cada intervalo operacional de 15 minutos y consolidar después**. El timestamp es auxiliar; la identidad temporal productiva es `fecha_operacional + hora_operacional + cuarto_hora`.

## Perfil Licitación 2025/02

| Parámetro | Configuración productiva |
|---|---|
| Contrato | `licitacion_2025_02` |
| Adjudicatario | Enel Generación Chile S.A. |
| Suministro | 1 de enero a 31 de diciembre de 2026 |
| Precio base | `98.699 US$/MWh` |
| Indexación | `a1 = 0`, `a2 = 1`, CPI de EE. UU. |
| Ventana CPI | 6 meses, con rezago contractual de 3 meses |
| PMMe | `86.072 US$/MWh` |
| Zona 2 | Alto Jahuel 220 kV |
| Zona 3 | Charrúa 220 kV |
| Granularidad productiva | 15 minutos |

La fuente ejecutable de estos valores es `config/contracts/licitacion_2025_02.toml`; los valores derivados no deben duplicarse en scripts ni planillas.

## Inicio rápido

Desde CMD de Windows:

```bat
cd /d C:\Trabajo\licitacion-2025-02-ma-dvc
uv sync --locked --extra dev
call .venv\Scripts\activate.bat
ma-dvc version
ma-dvc config check --contract licitacion_2025_02
```

Preparar y ejecutar un mes:

```bat
ma-dvc doctor 2026-06 --contract licitacion_2025_02
ma-dvc plan 2026-06 --contract licitacion_2025_02
ma-dvc run 2026-06 --contract licitacion_2025_02
```

El comando `run` crea una corrida nueva e inmutable:

```text
runs/<contract_id>/<YYYYMM>/<run_id>/
```

Validar, verificar, publicar y empaquetar:

```bat
ma-dvc validate run 2026-06 --contract licitacion_2025_02 --run <run_id>
ma-dvc verify "runs\licitacion_2025_02\202606\<run_id>"
ma-dvc publish 2026-06 --contract licitacion_2025_02 --run <run_id>
ma-dvc package 2026-06 --contract licitacion_2025_02 --run <run_id>
ma-dvc verify "packages\official\licitacion_2025_02\202606\<paquete>.zip"
```

`publish` y `package` rechazan corridas incompletas, no validadas, no verificables, producidas con Git dirty o construidas desde insumos no inmovilizados.

## Entregables

Una corrida aprobada conserva:

- configuración efectiva y código que produjo el cálculo;
- snapshots o referencias controladas de los insumos;
- artefactos canónicos MA/DVC;
- logs, métricas, controles y manifests SHA-256;
- `run_manifest.json` y su sidecar;
- publicación inmutable y puntero `current.json`.

El paquete mensual oficial es único para todos los destinatarios autorizados. Incluye el informe Excel values-only, datos canónicos permitidos, parámetros, controles, configuración, schemas, wheel, fuente productiva, lockfile, SBOM y checksums. Excluye datos raw, rutas personales, `.git`, `.venv`, respaldos y código legacy.

## Documentación

| Necesidad | Documento |
|---|---|
| Ejecutar, configurar y resolver incidencias | [Guía del operador](docs/GUIA_OPERADOR.md) |
| Comprender las fórmulas MA/DVC | [Especificación metodológica](docs/ESPECIFICACION_METODOLOGICA.md) |
| Consumir artefactos y schemas | [Contrato de datos](docs/CONTRATO_DATOS.md) |
| Comprender componentes y fronteras | [Arquitectura](docs/ARQUITECTURA.md) |
| Pruebas, validaciones, cobertura y rendimiento | [Validaciones y controles](docs/VALIDACIONES_Y_CONTROLES.md) |
| Replicar el cálculo fuera del entorno original | [Replicabilidad externa](docs/REPLICABILIDAD_EXTERNA.md) |
| Publicar y distribuir resultados | [Publicación de resultados](docs/PUBLICACION_RESULTADOS.md) |
| Roles, cambios, soporte y decisiones institucionales | [Gobernanza](docs/GOBERNANZA.md) |
| UAT, release y activos de distribución | [UAT y release](docs/UAT_Y_RELEASE.md) |
| Estado e historial de v0.4.0 | [Roadmap v0.4.0](docs/ROADMAP_V0.4.0.md) |
| Decisiones de arquitectura | [ADR](docs/adr/README.md) |
| Cambios por versión | [CHANGELOG](CHANGELOG.md) |
| Uso, titularidad y límites | [NOTICE](NOTICE.md) |
| Reporte privado de vulnerabilidades | [SECURITY](SECURITY.md) |
| Contribuciones | [CONTRIBUTING](CONTRIBUTING.md) |

## Principios no negociables

1. La configuración contractual es la única fuente de parámetros críticos.
2. El cálculo económico se realiza en Python con política numérica explícita.
3. El DVC se valoriza a 15 minutos antes de agregarse.
4. Una corrida sellada nunca se reabre ni se sobrescribe.
5. Los resultados oficiales se construyen solo desde una publicación verificada.
6. Los insumos mensuales y datos raw no se versionan ni se distribuyen por defecto.
7. Una regresión económica no se resuelve cambiando el baseline o la tolerancia.
8. Un cambio metodológico requiere especificación, pruebas, ADR y nueva versión.

## Calidad

La integración continua ejecuta Ruff, formato, Mypy estricto, validación de configuración y schemas, documentación canónica, pruebas Windows/Linux, cobertura global y de dominio, regresión económica, rendimiento sintético, build e instalación limpia. El resultado consolidado obligatorio es `CI · gate`.

## Gobernanza

La autoría técnica se registra en [AUTHORS.md](AUTHORS.md) y la revisión del repositorio en [.github/CODEOWNERS](.github/CODEOWNERS). La licencia, autorización de distribución, canal de soporte y contacto de seguridad para la entrega externa deben quedar aprobados institucionalmente antes de la release; la ausencia de un archivo `LICENSE` no concede derechos de uso o redistribución.
