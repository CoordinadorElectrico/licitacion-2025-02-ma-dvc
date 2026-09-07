# Redondeo de parámetros en v0.5.1

## Alcance

La política implementa la solicitud de tres decimales comunicada por el responsable del proyecto. La evidencia formal de la instrucción CNE, su vigencia y su alcance de republicación se conservan externamente; este documento no inventa un oficio ni una aprobación regulatoria.

Se adopta redondeo comercial `ROUND_HALF_UP`: los empates se alejan de cero. Si la instrucción formal especifica otra regla, no se debe publicar bajo esta interpretación sin ajustarla y volver a validar.

## Orden de operaciones

1. Promediar seis valores de la ventana CPI base y redondear el promedio a tres decimales.
2. Promediar seis valores de la ventana CPI mensual y redondear el promedio a tres decimales.
3. Aplicar el cociente de índices redondeados al precio base; redondear el precio resultante a tres decimales.
4. Multiplicar PMMe por cada multiplicador y redondear cada producto a tres decimales.
5. Usar precio y umbrales aplicados en MA; valorizar DVC sin introducir nuevos redondeos.

El CPI observado, el cociente intermedio, CMg, MAi y DVC no se redondean por esta política. El formato Excel no sustituye al cálculo.

## Controles con las referencias incluidas

| Magnitud | Valor aplicado |
|---|---:|
| Precio base | 98.699 |
| Index_2(0), abril–septiembre 2025 | 322.774 |
| Index_2(m), febrero 2026 | 323.885 |
| Precio indexado febrero | 99.039 |
| Index_2(m), julio 2026 | 327.241 |
| Precio indexado julio | 100.065 |
| 0.3 × PMMe | 25.822 |
| 0.5 × PMMe | 43.036 |
| 1 × PMMe | 86.072 |
| 1.5 × PMMe | 129.108 |
| 1.7 × PMMe | 146.322 |

Los esperados independientes están en `tests/golden/v0.5.1/pricing_expected.json`. Febrero y agosto prueban empates reales del promedio CPI. La serie incluida permite calcular el precio hasta septiembre; no acredita disponibilidad de los demás insumos de esos meses.

## Template y reportes

`MA_Licitacion2025_02_template.xlsx` se utiliza para el reporte MA. No proporciona el precio al motor productivo. El informe oficial se construye en Python por un generador distinto.

La copia del template se sincroniza con el contrato y CPI efectivos. El reporte utiliza valores Python; el control Excel opcional conserva `ROUND` y `AVERAGEIFS` independientes. Las ventanas incompletas no producen promedios parciales presentados como precios válidos.

Los cambios visuales se registran con `python -m tools.release.template_presentation --reason "descripción"`. La equivalencia semántica protege valores, fórmulas, nombres y tablas; un cambio de texto o estructura requiere revisión, no aprobación automática como estética.

## Histórico e impacto

No se reemplazan los esperados anteriores ni sus hashes. El perfil histórico sigue disponible para pruebas y snapshots antiguos. Una nueva corrida sobre un período pasado aplica la política nueva cuando su contrato efectivo la declara.

`python -m tools.uat.rounding_v051` compara dos corridas selladas. Exige mismos hashes de insumos y mismos CMg/energía; verifica el nuevo MA con un cálculo independiente y concilia `ΔDVC = Σ energía_equivalente × ΔMA`. Un `PASS` no implica delta cero ni autoriza sustituir una publicación anterior.

### Limpieza no funcional del template

`v0.5.1` distingue un cambio puramente visual de una limpieza deliberada de
contenido obsoleto. Cuando el ajuste necesita eliminar celdas constantes que
formaban parte de una representación antigua o duplicada, se registra con:

```text
python -m tools.release.template_presentation --scope presentation_plus_unused_content_cleanup --reason "justificación"
```

Ese scope solo se aprueba si la comparación contra el template congelado de
`v0.5.0` demuestra simultáneamente que no se agregaron ni modificaron celdas
existentes, no se eliminaron fórmulas, ninguna fórmula o nombre definido
depende de las celdas retiradas, no se eliminaron coordenadas que el runtime
sincroniza, y se conservaron hojas, nombres definidos y tablas. La aprobación
registra la lista exacta de celdas eliminadas y un baseline semántico
verificable en CI. No se debe etiquetar una eliminación de contenido como
`presentation_only`.
