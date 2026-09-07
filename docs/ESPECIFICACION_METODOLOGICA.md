# Especificación metodológica del cálculo MA/DVC

## 1. Propósito

Este documento define la metodología computacional implementada para la Licitación de Suministro 2025/02. Describe fórmulas, unidades, signos, granularidad e invariantes; no reemplaza las Bases, resoluciones ni antecedentes oficiales del proceso.

La configuración ejecutable se encuentra en `config/contracts/licitacion_2025_02.toml`, `config/tenders/licitacion_2025_02.toml` y sus referencias versionadas.

## 2. Jerarquía de fuentes

1. Bases, resoluciones y antecedentes contractuales identificados en el perfil.
2. Configuración contractual versionada.
3. Datasets oficiales o controlados con SHA-256.
4. Esta especificación.
5. Código y pruebas que implementan la especificación.

Ante una discrepancia, el cálculo no debe resolverla mediante una constante ad hoc. Debe corregirse la fuente canónica, documentarse el cambio y producirse una nueva corrida.

## 3. Alcance contractual

| Parámetro | Valor productivo |
|---|---|
| `P0` | `98.699 US$/MWh` |
| `a1` | `0` |
| `a2` | `1` |
| Índice 2 | CPI de EE. UU., serie configurada |
| Ventana | 6 observaciones mensuales |
| Rezago | 3 meses |
| PMMe | `86.072 US$/MWh` |
| Z2 | Alto Jahuel 220 kV |
| Z3 | Charrúa 220 kV |
| Período | enero–diciembre de 2026 |

Los umbrales se derivan de PMMe; no se mantienen como parámetros independientes.

## 4. Notación

| Símbolo | Definición | Unidad |
|---|---|---|
| `m` | mes evaluado | mes |
| `i` | intervalo operacional de 15 min | intervalo |
| `z` | zona de licitación | Z2/Z3 |
| `j` | retiro o clave regulada | identificador |
| `k` | punto de compra | barra |
| `P0` | precio base adjudicado | US$/MWh |
| `CMg(i,z)` | costo marginal del punto de oferta | US$/MWh |
| `PCi(i,z)` | precio computacional del mecanismo | US$/MWh |
| `MAi(i,z)` | ajuste del intervalo | US$/MWh |
| `Eeq(i,k,z)` | energía equivalente | MWh |
| `DVC(i,k,z)` | valorización del intervalo | US$ |

## 5. Precio mensual indexado

```text
PrecioEnergía(m)
=
P0 × [
    a1 × Index_1(m) / Index_1(0)
  + a2 × Index_2(m) / Index_2(0)
]
```

Para 2025/02, `a1 = 0` y `a2 = 1`:

```text
PrecioEnergía(m) = P0 × CPI(m) / CPI(0)
```

`CPI(0)` es el promedio aritmético de abril a septiembre de 2025. `CPI(m)` usa seis meses consecutivos, terminando en el tercer mes anterior al mes evaluado. Para junio de 2026, la ventana es octubre de 2025 a marzo de 2026.

Reglas:

- exactamente seis valores por ventana;
- meses consecutivos y sin duplicados;
- sin promedio parcial ni sustitución silenciosa;
- precisión completa durante el cálculo;
- meses, valores, fuentes y hashes registrados;
- precio mensual común a Z2 y Z3.

## 6. Mecanismo Especial de Ajuste

Umbrales:

```text
L03 = 0.3 × PMMe = 25.8216 US$/MWh
L05 = 0.5 × PMMe = 43.0360 US$/MWh
L15 = 1.5 × PMMe = 129.1080 US$/MWh
L17 = 1.7 × PMMe = 146.3224 US$/MWh
```

Definición de `PCi`:

```text
CMg > L17              → PCi = L17
L15 <= CMg <= L17      → PCi = CMg
L05 < CMg < L15        → PCi = PrecioEnergía(m)
L03 <= CMg <= L05      → PCi = CMg
CMg < L03              → PCi = L03
```

Luego:

```text
MAi(i,z) = PCi(i,z) - PrecioEnergía(m)
```

| Banda | Condición | MAi |
|---|---|---|
| `SUPERIOR_LIMITADO` | `CMg > L17` | `L17 - PrecioEnergía` |
| `SUPERIOR_ACTIVO` | `L15 <= CMg <= L17` | `CMg - PrecioEnergía` |
| `CENTRAL_SIN_AJUSTE` | `L05 < CMg < L15` | `0` |
| `INFERIOR_ACTIVO` | `L03 <= CMg <= L05` | `CMg - PrecioEnergía` |
| `INFERIOR_LIMITADO` | `CMg < L03` | `L03 - PrecioEnergía` |

Los bordes `L03`, `L05`, `L15` y `L17` pertenecen a las bandas activas indicadas. El cálculo se ejecuta por intervalo de 15 minutos; cualquier MA horario es derivado para presentación.

## 7. Calendario operacional

La clave de intervalo es:

```text
intervalo_operacional = {yyyymmdd}_{hora_operacional_02d}_{cuarto_hora}
```

La clave horaria es:

```text
fecha_operacional + hora_operacional
```

El sistema admite días de 23, 24 y 25 horas. No debe:

- unir por timestamp en un mes con cambio de hora;
- colapsar la hora 25 con la hora 1 del día siguiente;
- fabricar horas faltantes;
- asumir 720 horas para todos los meses.

`timestamp_referencia` es auxiliar y puede ser ambiguo.

## 8. Energía de retiro

`E_retiro(i,j)` es la energía observada para el intervalo y retiro objetivo. La implementación actual utiliza el campo configurado del balance valorizado y conserva el signo fuente.

```text
unidad = kWh por intervalo
signo esperado de retiro = negativo
```

Solo se incluyen registros del período, tipo y propietarios definidos en el maestro de la licitación.

## 9. Asignación al contrato

Para método directo:

```text
F_asig(j,m) = 1
```

Para método DX/MCYF:

```text
F_asig(j,m)
=
energía atribuida a Enel Generación y códigos CNE 2025/02
/
energía regulada total del grupo balance
```

El factor es mensual por propietario/grupo, finito y auditable. CGE Z2/Z3 usa método directo; las demás distribuidoras configuradas usan asignación DX.

Antes de dividir la energía por identidad contractual, el código recibido se normaliza y valida contra los 24 códigos permitidos de `2025/02`. El código fuente no se utiliza como llave productiva: se conserva en la auditoría junto con el código canónico, la regla aplicada y cualquier motivo de revisión. La whitelist literal y sus reglas de homologación están versionadas en `domain/canonical_contract_codes.py`.

```text
E_asig(i,j) = E_retiro(i,j) × F_asig(j,m)
```

`E_asig` conserva kWh y signo.

## 10. Factores de referenciación

`FR(j,k)` distribuye la energía de un retiro entre puntos de compra:

```text
Σ_k FR(j,k) = 1
```

dentro de la tolerancia contractual. Cuando existen restricciones CGE:

1. se filtran puntos habilitados;
2. se eliminan participaciones no permitidas;
3. se normalizan los factores restantes;
4. se registra factor original, habilitado y ajustado;
5. una suma habilitada cero impide valorizar.

## 11. Pérdidas zonales

`FPZ(s,m)` es el factor mensual del sistema zonal asociado al retiro. Debe ser único, positivo, finito, trazable y aplicable al mes. Una corrección obliga a recalcular desde energía en punto de compra.

## 12. Energía en punto de compra

```text
E_pc(i,k,z)
=
E_asig(i,j,z) × FR_ajustado(j,k,z) × FPZ(s,m)
```

- unidad: kWh por intervalo;
- conserva el signo;
- se agrega por zona, punto de compra e intervalo;
- registra filas fuente y reconciliaciones.

## 13. Modulación y energía equivalente

```text
F_mod(k,z,m) = fm(k,m) / fm_PO(z,m)
```

Puntos de oferta:

```text
Z2 → Alto Jahuel 220 kV
Z3 → Charrúa 220 kV
```

```text
Eeq(i,k,z) [MWh]
=
E_pc(i,k,z) [kWh] × F_mod(k,z,m) / -1000
```

El divisor convierte kWh a MWh y transforma el retiro negativo en energía equivalente positiva. Eeq representa solo la energía atribuible al contrato, no el retiro total de la distribuidora.

## 14. DVC quinceminutal

```text
DVC(i,k,z) [US$]
=
Eeq(i,k,z) [MWh] × MAi(i,z) [US$/MWh]
```

El cruce se realiza por zona e `intervalo_operacional`. No se redondea antes de agregar.

## 15. Consolidación horaria y mensual

```text
DVC(h,z) = Σ_i Σ_k DVC(i,k,z)
Eeq(h,z) = Σ_i Σ_k Eeq(i,k,z)
DVC(h,total) = DVC(h,Z2) + DVC(h,Z3)
```

MA horario equivalente, solo para reporte:

```text
si |Eeq(h,z)| > tolerancia:
    MAeq(h,z) = DVC(h,z) / Eeq(h,z)
si no:
    MAeq(h,z) = null
```

Mensual:

```text
DVC(m,z) = Σ_h DVC(h,z)
DVC(m,total) = DVC(m,Z2) + DVC(m,Z3)
```

Debe reconciliar:

```text
Σ DVC 15 min = Σ DVC hora = DVC mensual
```

## 16. Precisión y redondeo contractual

`v0.5.1` incorpora `cne_parameters_3dp_v1`, definido en `[rounding]` del contrato. Se usa `Decimal` y `ROUND_HALF_UP` a `0.001`, sin modificar el contexto global.

Primero se promedian las seis observaciones completas de cada ventana; luego se redondean `Index_2(0)` e `Index_2(m)` a tres decimales. Con `a1=0`, `a2=1`, se calcula `P0 × Index_2(m) / Index_2(0)` usando esos índices y se redondea el precio resultante a tres decimales. No se redondea previamente el cociente.

Los productos `0.3`, `0.5`, `1`, `1.5`, `1.7` por PMMe se calculan y redondean individualmente antes de aplicar las bandas. El valor `1×PMMe` no se reconstruye a partir de `0.5×PMMe` ya redondeado.

CMg, PCi cuando toma CMg, MAi, energía equivalente, FR, modulación y DVC no reciben redondeos adicionales. Los resúmenes conservan los promedios originales como trazabilidad y distinguen los valores aplicados.

Un contrato efectivo antiguo sin `[rounding]` conserva `legacy_full_precision_v1`. Las corridas históricas se validan con su snapshot, nunca con la política nueva por defecto. Los resultados nuevos deben compararse por impacto explicado; no tienen obligación de igualar los totales de v0.5.0.

El detalle y los casos de control están en [Redondeo v0.5.1](REDONDEO_V0.5.1.md).


## 17. Unidades y signos

| Variable | Unidad/signo |
|---|---|
| CMg, PrecioEnergía, PCi, MAi | US$/MWh |
| retiro, asignada, punto de compra | kWh; retiro negativo |
| energía equivalente | MWh; positiva para retiro normalizado |
| DVC | US$; signo determinado por MAi |
| FR, pérdidas, modulación | adimensional |

## 18. Invariantes

- coeficientes de indexación suman 1;
- ventana CPI completa y única;
- PMMe y bandas coherentes;
- un MAi por zona e intervalo;
- intervalos sin duplicados;
- asignación directa o DX definida para cada propietario;
- FR normalizado;
- pérdidas y modulación aplicables al período;
- energía y DVC reconciliadas por zona y total;
- cardinalidad temporal compatible con calendario observado;
- manifests y hashes íntegros.

## 19. Errores y advertencias

Son críticos: input faltante, hash incorrecto, ventana CPI incompleta, factor ambiguo, duplicado operacional, FR sin punto habilitado, discrepancia de DVC, schema inválido o manifest manipulado.

Una advertencia solo es aceptable si la política la clasifica como no bloqueante y queda registrada. La ausencia de datos futuros fuera del mes evaluado puede ser advertencia; la ausencia de un dato requerido para el mes es FAIL.

## 20. Baseline y gestión de cambios

El baseline 2026S1 está en `tests/golden/2026S1/expected_totals.json`. Un cambio metodológico requiere:

- antecedente y aprobación;
- actualización de configuración y especificación;
- ADR cuando sea estructural;
- schema/versionado compatible;
- regresión económica y pruebas de frontera;
- CHANGELOG y release nueva.

El baseline no se modifica para aceptar una regresión.

## Invariante de la release `v0.5.0`

La GUI, la operación multiperíodo, el ingreso de insumos y la distribución Windows no alteran precio indexado, PCi, MA, asignación contractual, pérdidas, energía equivalente ni DVC. La aceptación exige paridad con el baseline liberado de `v0.4.0` y conciliación CNE.
