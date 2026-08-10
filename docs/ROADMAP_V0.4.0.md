# Roadmap de release `v0.4.0`

## 1. Estado actual

`v0.4.0` está en preparación sobre la rama `dev`. La versión estable publicada sigue siendo `v0.3.1` hasta completar UAT, aprobación institucional y release.

Capacidades implementadas:

- paquete Python y CLI `ma-dvc`;
- configuración contractual/licitaria tipada;
- motor MA y DVC en Python;
- calendario operacional 23/24/25 horas;
- artefactos canónicos y schemas versionados;
- corridas inmutables, manifests, snapshots y hashes;
- validación formal, verificación y publicación;
- CI Windows/Linux, cobertura y regresión 2026S1;
- benchmark formal `v0.3.1 → v0.4.0` sin regresión aceptada;
- reporte y paquete oficial único, verificable y reproducible;
- documentación operativa, técnica y de replicabilidad consolidada.

## 2. Criterios de release pendientes

Antes del tag `v0.4.0` se debe completar:

1. ejecutar enero–junio de 2026 desde un entorno limpio;
2. verificar horas, energía equivalente y DVC contra el golden;
3. ejecutar al menos una réplica por una segunda persona autorizada;
4. revisar el paquete oficial y el Excel de cada período requerido;
5. confirmar el canal institucional de soporte y vulnerabilidades;
6. aprobar titularidad, alcance y distribución descritos en `NOTICE.md`;
7. resolver y aprobar la deriva registrada en `tests/golden/2026S1/reference_state_drift.json`;
8. actualizar versión, README y CHANGELOG desde estado pre-release;
9. abrir PR `dev → main` con `CI · gate = Success`;
10. crear tag firmado/anotado `v0.4.0`;
11. construir wheel, source, documentación, SBOM y checksums desde el tag;
12. regenerar el paquete externo desde una corrida asociada al tag;
13. sincronizar `main` y `dev` después de la release.

## 3. Gates económicos

La release debe reproducir el baseline de `tests/golden/2026S1/expected_totals.json` dentro de las tolerancias gobernadas.

| Período | Horas | Eeq total MWh | DVC total US$ aproximado |
|---|---:|---:|---:|
| 202601 | 744 | 132125.826797 | -4988571.085826 |
| 202602 | 672 | 112881.412744 | -4149513.445221 |
| 202603 | 744 | 104421.311305 | -3066037.311157 |
| 202604 | 721 | 98598.782391 | -2614176.172894 |
| 202605 | 744 | 108978.211460 | -869078.103041 |
| 202606 | 720 | 112159.234687 | 541580.674377 |
| **2026S1** | **4345** | **669164.779385** | **-15145795.443761** |

La precisión autoritativa permanece en el JSON golden.

## 4. Decisiones institucionales de salida

El estado por defecto es distribución controlada. Antes de una entrega externa definitiva debe quedar evidencia de aprobación sobre:

- titularidad y derechos de distribución;
- destinatarios autorizados;
- tratamiento de inputs restringidos;
- canal de soporte;
- canal de reporte de vulnerabilidades;
- responsabilidad sobre resultados y pronunciamientos regulatorios;
- retención de paquetes y evidencias.

`NOTICE.md` documenta la política conservadora vigente mientras no exista una autorización más amplia.

## 5. Trabajo posterior a `v0.4.0`

No bloquea la release inicial:

- incorporar otros contratos mediante perfiles tipados;
- generalizar schemas horarios para topologías distintas de Z2/Z3;
- automatizar adquisición de inputs cuando exista una fuente aprobada;
- incorporar almacenamiento remoto institucional para runs/paquetes;
- fortalecer firma de artefactos y attestation de build;
- retirar compatibilidad v0.3 cuando sus consumidores hayan migrado;
- evaluar una interfaz gráfica sin duplicar el motor.

## 6. Definición de terminado

`v0.4.0` está terminada cuando otra persona puede instalar, ejecutar, verificar, publicar y replicar el cálculo con la documentación disponible, sin intervención manual oculta y preservando el baseline económico.
