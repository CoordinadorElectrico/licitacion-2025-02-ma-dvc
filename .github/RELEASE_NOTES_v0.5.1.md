# MA/DVC v0.5.1 — Redondeo contractual de parámetros a tres decimales

Esta versión incorpora el ajuste de precisión comunicado para la Licitación de Suministro 2025/02. El redondeo forma parte del cálculo, no solo de la presentación del informe.

## Cambios

- `Index_2(0)` y `Index_2(m)` se redondean a tres decimales después de promediar sus seis observaciones y antes de aplicar la indexación.
- El precio indexado, calculado con esos índices, se redondea a tres decimales.
- Cada producto `0.3`, `0.5`, `1`, `1.5` y `1.7` por PMMe se redondea individualmente antes de aplicar las bandas MA.
- Se usa `ROUND_HALF_UP`, sin redondear adicionalmente CMg, MAi, energía, FR, modulación ni DVC.
- El informe oficial y el reporte MA presentan los parámetros aplicados con tres decimales y una nota de alcance.
- El template sigue siendo un recurso de reporte; la copia de ejecución se sincroniza con la configuración. Los cambios visuales quedan sujetos a control semántico.

## Trazabilidad y compatibilidad

El perfil nuevo es `cne_parameters_3dp_v1`. Los contratos efectivos históricos sin ese perfil conservan `legacy_full_precision_v1`.

Los resultados nuevos pueden diferir de v0.5.0. No se sobrescriben goldens, corridas, publicaciones ni packages anteriores. Las comparaciones de impacto verifican insumos y energía equivalentes y explican el delta; no exigen que el delta sea cero.

La disponibilidad del software no constituye por sí sola autorización para reemplazar publicaciones de períodos anteriores.

## Controles de referencia

Con las referencias CPI incluidas: base `322.774`; febrero de 2026: índice `323.885`, precio `99.039 US$/MWh`; julio: índice `327.241`, precio `100.065 US$/MWh`.

Con PMMe `86.072 US$/MWh`, los cinco productos aplicados son `25.822`, `43.036`, `86.072`, `129.108` y `146.322 US$/MWh`.

## Distribución

Utilice `MA-DVC-0.5.1-windows-x64.zip`, extraiga la carpeta completa y ejecute `MA-DVC.exe`. La distribución es autocontenida y no incluye insumos mensuales de operación. Verifique el sidecar y `CHECKSUMS.sha256` antes de usar los artefactos.

Microsoft Defender, integridad, provenance y smoke deben estar aprobados para publicar. Authenticode se declara en `SIGNING.json`; `NOT_CONFIGURED` significa que esta distribución no está firmada por un editor institucional.

Las evidencias y los resultados de validación efectivamente ejecutados se adjuntan a la release. Consulte `README.md` y `docs/REDONDEO_V0.5.1.md` para el alcance completo.
