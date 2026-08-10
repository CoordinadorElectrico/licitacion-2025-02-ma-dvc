# Registro de release `v0.4.0`

## 1. Estado

`v0.4.0` es la primera release estable del motor auditable MA/DVC de la Licitación de Suministro 2025/02. La distribución es controlada y se rige por [`NOTICE.md`](../NOTICE.md).

La versión anterior `v0.3.1` permanece como baseline técnico de regresión 2026S1.

## 2. Capacidades entregadas

- paquete Python y CLI `ma-dvc`;
- configuración contractual y licitaria tipada;
- motor MA y DVC en Python a 15 minutos;
- calendario operacional 23/24/25 horas;
- artefactos canónicos y schemas versionados;
- corridas inmutables, manifests, snapshots y SHA-256;
- validación formal, verificación y publicación explícita;
- CI Windows/Linux, cobertura y regresión 2026S1;
- benchmark formal sin regresión frente a `v0.3.1`;
- reporte y paquete oficial único, verificable y reproducible;
- documentación operativa, técnica, de gobernanza y replicabilidad;
- UAT enero–junio desde wheel limpio y réplica por segunda persona.

## 3. Baseline económico

| Período | Horas | Eeq total MWh | DVC total US$ aproximado |
|---|---:|---:|---:|
| 202601 | 744 | 132125.826797 | -4988571.085826 |
| 202602 | 672 | 112881.412744 | -4149513.445221 |
| 202603 | 744 | 104421.311305 | -3066037.311157 |
| 202604 | 721 | 98598.782391 | -2614176.172894 |
| 202605 | 744 | 108978.211460 | -869078.103041 |
| 202606 | 720 | 112159.234687 | 541580.674377 |
| **2026S1** | **4345** | **669164.779385** | **-15145795.443761** |

La precisión y tolerancias autoritativas están en `tests/golden/2026S1/expected_totals.json`.

## 4. Gobernanza de salida

La release técnica no amplía por sí sola permisos de uso o redistribución. La entrega a terceros requiere:

- autorización institucional;
- destinatarios y canal definidos;
- clasificación de información;
- soporte y vulnerabilidades;
- revisión de `reference_state_drift.json`;
- preservación de paquetes y evidencias.

## 5. Activos

La GitHub Release conserva:

- source archive del tag;
- wheel;
- lockfile y requirements;
- SBOM;
- manifest y checksums;
- evidencia UAT sanitizada;
- paquete oficial representativo y sidecar.

Los inputs brutos se distribuyen solo por canales autorizados y se verifican mediante hashes.

## 6. Trabajo posterior

- incorporar nuevos contratos mediante perfiles tipados;
- generalizar schemas para topologías distintas de Z2/Z3;
- automatizar adquisición de inputs cuando exista fuente aprobada;
- incorporar almacenamiento remoto institucional;
- fortalecer firma y attestation de builds;
- retirar compatibilidad v0.3 cuando sus consumidores hayan migrado;
- evaluar una interfaz gráfica sin duplicar el motor.

## 7. Soporte

Las versiones `0.4.x` reciben soporte para uso autorizado según [`SECURITY.md`](../SECURITY.md) y [`GOBERNANZA.md`](GOBERNANZA.md). El software no constituye pronunciamiento regulatorio ni reemplaza la revisión institucional de inputs y resultados.
