# Motor contractual de precio y MA en Python

## Licitación de Suministro 2025/02

**Versión objetivo:** `v0.4.0`
**Estado:** implementación de la Fase 5 de `plan0.4`
**Motor productivo:** `python_decimal`

---

## 1. Propósito

Este documento describe el motor productivo que calcula en Python puro:

```text
Index_2(0)
Index_2(m)
PrecioEnergía(m)
PCi
MAi
```

El motor reemplaza a Microsoft Excel como fuente de verdad del cálculo económico. La plantilla Excel continúa utilizándose para:

- presentación del reporte MA;
- revisión humana;
- control independiente opcional de paridad.

La ejecución productiva de MA ya no requiere Microsoft Excel instalado.

---

## 2. Fuentes de configuración

El motor utiliza exclusivamente referencias tipadas y versionadas:

```text
config/contracts/licitacion_2025_02.toml
config/references/cpi.toml
inputs/reference/cpi/cpi_cne.csv
```

Los parámetros contractuales críticos no se mantienen como constantes duplicadas en los scripts.

Parámetros principales:

```text
P0 = 98,699 US$/MWh
a1 = 0
a2 = 1
PMMe = 86,072 US$/MWh
ventana CPI = 6 meses
rezago = 3 meses
```

---

## 3. Precisión numérica

Todos los cálculos económicos del motor utilizan `decimal.Decimal`.

Principios:

- no se usa aritmética binaria `float` para construir el precio, PCi o MAi;
- no se redondean resultados intermedios;
- los CSV se escriben como texto decimal plano;
- el redondeo se aplica únicamente en salidas de presentación cuando corresponde;
- el valor cero se escribe como `0`, no mediante notación exponencial.

---

## 4. Cálculo de `Index_2(0)`

`Index_2(0)` es el promedio aritmético de la ventana base contractual:

```text
abril de 2025 a septiembre de 2025
```

La ventana debe contener exactamente seis observaciones CPI válidas.

```text
Index_2(0)
=
Σ CPI_base / 6
```

Para la Licitación 2025/02:

```text
Index_2(0) = 322,7741666666666666666666667
```

Si falta una observación o existen meses duplicados, el cálculo termina con error controlado.

---

## 5. Cálculo de `Index_2(m)`

Para un mes de cálculo `m`:

1. se identifica el tercer mes anterior;
2. ese mes corresponde al extremo final de la ventana;
3. se toman seis meses consecutivos hacia atrás;
4. se exige que las seis observaciones estén disponibles;
5. se calcula el promedio aritmético.

Ejemplo para junio de 2026:

```text
mes evaluado: junio de 2026
mes ancla:    marzo de 2026
ventana:      octubre de 2025 a marzo de 2026
Index_2(m):   325,871
```

No se permite calcular precios mediante una ventana incompleta. Excel puede ignorar celdas vacías al promediar; el motor Python lo prohíbe explícitamente.

---

## 6. Precio de energía indexado

La formulación general es:

```text
PrecioEnergía(m)
=
P0 × [
  a1 × Index_1(m) / Index_1(0)
  +
  a2 × Index_2(m) / Index_2(0)
]
```

Para la oferta adjudicada:

```text
a1 = 0
a2 = 1
```

Por tanto:

```text
PrecioEnergía(m)
=
P0 × Index_2(m) / Index_2(0)
```

El precio es mensual, único y común a Z2 y Z3. No cambia entre intervalos ni se confunde con `PCi`.

Precios de referencia del primer semestre de 2026:

| Período | PrecioEnergía [US$/MWh] |
|---|---:|
| 2026-01 | 98,90311045648531351899806106 |
| 2026-02 | 99,03852156332213699464796077 |
| 2026-03 | 99,11461067980967084829692588 |
| 2026-04 | 99,22693513576313676486914229 |
| 2026-05 | 99,37009275680364754511022925 |
| 2026-06 | 99,64596039749153820137402574 |

---

## 7. Umbrales del mecanismo

Todos los umbrales se derivan desde el PMMe tipado:

```text
0,3 × PMMe = 25,8216 US$/MWh
0,5 × PMMe = 43,0360 US$/MWh
1,5 × PMMe = 129,1080 US$/MWh
1,7 × PMMe = 146,3224 US$/MWh
```

No se almacena manualmente `146,3324`. El límite superior correcto es `146,3224`.

---

## 8. Definición de PCi y MAi

`PCi` es la variable auxiliar resultante de aplicar las bandas del mecanismo al CMg del intervalo.

`MAi` se calcula como:

```text
MAi = PCi - PrecioEnergía(m)
```

Las cinco bandas exactas son:

| Condición del CMg | Banda canónica | PCi |
|---|---|---:|
| `CMg < 0,3 × PMMe` | `inferior_limitado` | `0,3 × PMMe` |
| `0,3 × PMMe ≤ CMg ≤ 0,5 × PMMe` | `inferior_activo` | `CMg` |
| `0,5 × PMMe < CMg < 1,5 × PMMe` | `central_sin_ajuste` | `PrecioEnergía` |
| `1,5 × PMMe ≤ CMg ≤ 1,7 × PMMe` | `superior_activo` | `CMg` |
| `CMg > 1,7 × PMMe` | `superior_limitado` | `1,7 × PMMe` |

Los bordes `0,3`, `0,5`, `1,5` y `1,7` se prueban individualmente.

---

## 9. Esquema canónico MAi

La salida productiva incorpora explícitamente:

```text
cmg_usd_mwh
precio_energia_indexado_usd_mwh
pci_usd_mwh
pmme_usd_mwh
limite_inferior_usd_mwh
limite_activacion_inferior_usd_mwh
limite_activacion_superior_usd_mwh
limite_superior_usd_mwh
banda_ma
mai_usd_mwh
motor_calculo
```

El campo histórico:

```text
precio_contrato_usd_mwh
```

no forma parte del esquema productivo nuevo. En las salidas anteriores representaba realmente `PCi`, por lo que su nombre era semánticamente incorrecto.

---

## 10. Flujo productivo MA

```text
CMg 15min por punto de oferta
→ construir identidad operacional
→ cargar contrato y CPI
→ calcular Index_2(0)
→ calcular Index_2(m)
→ calcular PrecioEnergía(m)
→ aplicar banda a cada CMg
→ calcular PCi y MAi
→ escribir CSV, resumen y manifest
→ generar reporte Excel desde resultados Python
```

La plantilla Excel no recalcula el motor productivo. Las columnas J y K de las hojas de datos reciben los valores `PCi` y `MAi` ya calculados.

---

## 11. Reporte Excel

El reporte Excel:

- conserva la presentación histórica;
- carga CMg desde las fuentes procesadas;
- carga PCi y MAi desde los CSV Python;
- incorpora la hoja `Parametros_Python`;
- registra motor, P0, coeficientes, índices, precio, PMMe y umbrales;
- no necesita Excel COM para generarse.

Las fórmulas históricas pueden permanecer en la plantilla exclusivamente como control independiente, no como fuente productiva.

---

## 12. Control opcional Excel

En Windows con Microsoft Excel instalado:

```bat
ma-dvc validate excel-ma 2026-06
```

El comando:

1. crea un workbook temporal;
2. carga los CMg de la corrida;
3. replica las fórmulas históricas;
4. recalcula con Excel COM;
5. compara PCi, MAi y PrecioEnergía contra Python;
6. informa `PASS` o `FAIL`.

Opciones útiles:

```bat
ma-dvc validate excel-ma 2026-06 --json
ma-dvc validate excel-ma 2026-06 --mai-dir _runs\fase5_ma_python\202606 --output-json _runs\excel_ma_202606.json
ma-dvc validate excel-ma 2026-06 --mai-dir _runs\fase5_ma_python\202606 --keep-workbook _runs\excel_ma_202606.xlsx
```

Este control es opcional y no alimenta el cálculo productivo.

---

## 13. Paridad del primer semestre de 2026

La herramienta:

```bat
python tools\validation\validate_ma_parity_2026s1.py
```

recalcula el motor Python sobre los CMg aprobados y compara contra los resultados MAi de `v0.3.1`.

Debe verificar 12 combinaciones:

```text
6 meses × 2 zonas
```

Criterio:

```text
0 diferencias PCi fuera de tolerancia
0 diferencias MAi fuera de tolerancia
0 diferencias PrecioEnergía fuera de tolerancia
```

Los resultados se escriben localmente en `_runs/` y no se versionan.

---

## 14. Errores críticos

El motor detiene la ejecución ante:

- CPI faltante dentro de una ventana requerida;
- CPI duplicado para un mismo mes;
- `Index_2(0) = 0`;
- precio de energía no positivo;
- CMg no numérico;
- intervalos operacionales duplicados;
- cantidad de intervalos distinta del perfil esperado;
- desalineación entre CMg y MAi durante el reporte;
- diferencias Excel/Python superiores a la tolerancia del control opcional.

---

## 15. Invariantes

Deben cumplirse:

```text
observaciones Index_2(0) = 6
observaciones Index_2(m) = 6
MAi = PCi - PrecioEnergía
PCi = PrecioEnergía en banda central
PrecioEnergía Z2 = PrecioEnergía Z3 para el mismo mes
umbral superior = 146,3224 US$/MWh
motor_calculo = python_decimal
```

---

## 16. Compatibilidad

El lector DVC acepta temporalmente el antiguo campo mal nombrado para poder leer resultados históricos. Sin embargo:

- las salidas nuevas solo publican nombres canónicos;
- el motor MA no escribe `precio_contrato_usd_mwh`;
- la compatibilidad se retirará conforme al ADR 0006;
- el golden baseline 2026S1 protege la equivalencia económica.
