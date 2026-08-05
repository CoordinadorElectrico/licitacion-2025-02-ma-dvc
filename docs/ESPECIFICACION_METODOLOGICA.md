# Especificación metodológica del cálculo MA/DVC

## Licitación de Suministro 2025/02

**Identificador del documento:** `MET-MA-DVC-2025-02`
**Versión documental:** `1.0.0`
**Versión objetivo del software:** `v0.4.0`
**Estado:** aprobada para implementación
**Responsable técnico principal:** Álvaro Arteaga
**Organización:** Coordinador Eléctrico Nacional

---

## 1. Propósito

Este documento define, sin ambigüedad, la metodología computacional que debe implementar la aplicación `licitacion-2025-02-ma-dvc` para calcular el Mecanismo Especial de Ajuste de Precios, MA, y la Diferencia de Valorización del Contrato, DVC, asociados a la Licitación de Suministro 2025/02.

La especificación cumple cuatro funciones:

1. establecer el significado de cada variable económica y energética;
2. fijar fórmulas, unidades, signos, bordes y reglas temporales;
3. definir invariantes que todo resultado productivo debe satisfacer;
4. constituir la referencia funcional contra la cual se implementará y probará `v0.4.0`.

La refactorización de `v0.4.0` no puede alterar los resultados económicos aceptados para enero–junio de 2026 salvo que exista una corrección metodológica, normativa o de insumo expresamente aprobada y documentada.

---

## 2. Alcance

Esta especificación cubre:

- indexación mensual del precio de energía del contrato;
- determinación del MA por intervalo operacional;
- extracción de retiros regulados atribuibles a la licitación;
- asignación contractual mediante método directo o Asignación DX;
- aplicación de factores de referenciación;
- aplicación de factores de pérdidas;
- restricciones de puntos de compra cuando correspondan;
- modulación entre punto de compra y punto de oferta;
- construcción de energía equivalente;
- valorización DVC a 15 minutos;
- consolidación horaria operacional;
- consolidación mensual;
- controles, tolerancias y reglas de error.

No cubre:

- la determinación institucional de los CMg;
- la elaboración oficial de la Asignación DX;
- el cálculo oficial de los factores de referenciación, pérdidas o modulación;
- la aprobación regulatoria de los resultados;
- la publicación externa, que se regirá por procedimientos específicos de publicación.

---

## 3. Jerarquía de fuentes

La aplicación debe diferenciar entre fuentes normativas, fuentes oficiales de datos y decisiones de implementación.

### 3.1 Fuentes normativas y contractuales

Corresponden, según su vigencia y aplicabilidad, a:

- Bases de la Licitación de Suministro 2025/02;
- actos de adjudicación y antecedentes del contrato;
- informe técnico de Precio de Nudo de Corto Plazo utilizado para definir el PMMe;
- decretos de precios de nudo vigentes para factores de modulación;
- resoluciones o publicaciones de la CNE para índices aplicables;
- instrucciones formales que emitan los organismos competentes.

### 3.2 Fuentes oficiales de datos

Incluyen:

- costos marginales de los puntos de oferta;
- balances valorizados de distribución;
- archivo mensual de Asignación DX;
- tablas oficiales de factores de referenciación;
- factores de pérdidas zonales;
- restricciones de puntos de compra;
- factores de modulación vigentes.

### 3.3 Decisiones computacionales

Son decisiones de software que no sustituyen la fuente normativa:

- nombres canónicos de variables;
- formatos de archivo;
- claves de cruce;
- política de tipos numéricos;
- tolerancias de regresión;
- estructura de manifests;
- manejo de errores;
- organización de corridas.

Toda diferencia entre una decisión computacional y una fuente normativa debe resolverse a favor de la fuente normativa y documentarse mediante una decisión arquitectónica o metodológica.

---

## 4. Notación

| Símbolo | Significado |
|---|---|
| `m` | mes de cálculo |
| `i` | intervalo operacional de 15 minutos |
| `h` | hora operacional |
| `j` | punto o barra de retiro |
| `k` | punto de compra |
| `z` | zona contractual, `Z2` o `Z3` |
| `P0` | precio base adjudicado, en US$/MWh |
| `PrecioEnergía(m)` | precio mensual indexado del contrato |
| `CMg(i,z)` | costo marginal del intervalo en el punto de oferta de la zona |
| `PMMe` | componente de energía del Precio Medio de Mercado aplicable |
| `PCi(i,z)` | precio resultante auxiliar del mecanismo antes de restar `PrecioEnergía(m)` |
| `MAi(i,z)` | mecanismo de ajuste del intervalo |
| `E_retiro(i,j)` | energía de retiro observada en balance |
| `F_asig(j,m)` | factor de asignación de la Licitación 2025/02 |
| `E_asig(i,j)` | energía de retiro atribuible a la licitación |
| `FR(j,k)` | factor de referenciación desde retiro `j` a punto de compra `k` |
| `FPZ(s,m)` | factor de pérdidas del sistema `s` y mes `m` |
| `E_pc(i,k,z)` | energía en punto de compra, con signo del balance |
| `fm(k,m)` | factor de modulación de energía del punto de compra |
| `fm_PO(z,m)` | factor de modulación del punto de oferta de la zona |
| `Eeq(i,k,z)` | energía equivalente para valorización DVC |
| `DVC(i,k,z)` | DVC del intervalo y punto de compra |
| `DVC(h,z)` | DVC consolidada de la hora operacional |
| `DVC(m,z)` | DVC mensual de la zona |
| `MAeq(h,z)` | MA horario equivalente derivado |

---

## 5. Parámetros contractuales vigentes para la Licitación 2025/02

La configuración contractual deberá representar, como mínimo:

```text
P0                = 98,699 US$/MWh
a1                = 0
a2                = 1
PMMe              = 86,072 US$/MWh
Punto de oferta Z2 = Alto Jahuel 220 kV
Punto de oferta Z3 = Charrúa 220 kV
Rezago de índice   = 3 meses
Ventana de índice = 6 valores mensuales
```

Los parámetros no deben duplicarse manualmente en código, gráficos, plantillas y archivos de configuración. `v0.4.0` deberá disponer de una única fuente contractual tipada y derivar de ella todos los valores dependientes.

---

## 6. Precio mensual indexado del contrato

### 6.1 Fórmula general

El precio mensual de energía se determina como:

```text
PrecioEnergía(m)
=
P0 × [
    a1 × Index_1(m) / Index_1(0)
  + a2 × Index_2(m) / Index_2(0)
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

### 6.2 Índice base `Index_2(0)`

`Index_2(0)` corresponde al promedio aritmético de los seis valores mensuales de CPI que conforman la ventana base definida para la oferta.

Para esta licitación, la ventana base corresponde a abril–septiembre de 2025.

La aplicación deberá:

- exigir exactamente seis valores numéricos;
- rechazar valores faltantes;
- conservar la precisión completa de entrada;
- no redondear el promedio durante el cálculo;
- registrar los seis meses utilizados y sus fuentes.

### 6.3 Índice mensual `Index_2(m)`

Para cada mes `m`, `Index_2(m)` es el promedio de seis valores mensuales, contando regresivamente desde el tercer mes anterior al mes evaluado.

Ejemplo para junio de 2026:

```text
Mes evaluado:       junio de 2026
Tercer mes anterior: marzo de 2026
Ventana:             octubre de 2025 a marzo de 2026
```

Reglas obligatorias:

1. la ventana debe contener exactamente seis meses consecutivos;
2. cada mes debe tener un único valor numérico;
3. no se permiten promedios parciales;
4. no se permite sustituir silenciosamente un índice faltante;
5. cualquier sustitución instruida por la autoridad debe estar registrada como dato oficial, con fuente y observación;
6. el precio no se calcula si la ventana está incompleta.

### 6.4 Semántica de `PrecioEnergía(m)`

`PrecioEnergía(m)`:

- es mensual;
- es común a Z2 y Z3;
- es constante para todos los intervalos del mes;
- no es el CMg;
- no es `PCi`;
- no cambia por barra de oferta ni por banda del MA.

---

## 7. Mecanismo de Ajuste de Precios

### 7.1 Umbrales derivados

Todos los umbrales deben derivarse desde `PMMe`:

```text
L_03 = 0,3 × PMMe = 25,8216 US$/MWh
L_05 = 0,5 × PMMe = 43,0360 US$/MWh
L_15 = 1,5 × PMMe = 129,1080 US$/MWh
L_17 = 1,7 × PMMe = 146,3224 US$/MWh
```

No se permite almacenar manualmente estos cuatro valores como constantes independientes de `PMMe`.

### 7.2 Definición de `PCi`

`PCi` es una variable computacional auxiliar utilizada para expresar de manera uniforme las cinco reglas del mecanismo.

No representa el precio mensual indexado del contrato.

Se define como:

```text
si CMg(i,z) > L_17:
    PCi(i,z) = L_17

si L_15 <= CMg(i,z) <= L_17:
    PCi(i,z) = CMg(i,z)

si L_05 < CMg(i,z) < L_15:
    PCi(i,z) = PrecioEnergía(m)

si L_03 <= CMg(i,z) <= L_05:
    PCi(i,z) = CMg(i,z)

si CMg(i,z) < L_03:
    PCi(i,z) = L_03
```

### 7.3 Definición de `MAi`

```text
MAi(i,z) = PCi(i,z) - PrecioEnergía(m)
```

La formulación equivalente por bandas es:

| Código canónico | Condición | `MAi(i,z)` |
|---|---|---|
| `SUPERIOR_LIMITADO` | `CMg > L_17` | `L_17 - PrecioEnergía(m)` |
| `SUPERIOR_ACTIVO` | `L_15 <= CMg <= L_17` | `CMg - PrecioEnergía(m)` |
| `CENTRAL_SIN_AJUSTE` | `L_05 < CMg < L_15` | `0` |
| `INFERIOR_ACTIVO` | `L_03 <= CMg <= L_05` | `CMg - PrecioEnergía(m)` |
| `INFERIOR_LIMITADO` | `CMg < L_03` | `L_03 - PrecioEnergía(m)` |

### 7.4 Inclusión de bordes

Los bordes se tratan exactamente así:

```text
CMg = 0,3 × PMMe → INFERIOR_ACTIVO
CMg = 0,5 × PMMe → INFERIOR_ACTIVO
CMg = 1,5 × PMMe → SUPERIOR_ACTIVO
CMg = 1,7 × PMMe → SUPERIOR_ACTIVO
```

En los bordes `0,3` y `1,7`, la fórmula activa y la limitada entregan el mismo valor numérico, pero el código de banda debe respetar esta especificación para evitar ambigüedad semántica.

### 7.5 Granularidad de cálculo

La implementación productiva aplica la función MA sobre cada intervalo operacional de 15 minutos:

```text
CMg 15min → PCi 15min → MAi 15min
```

La salida horaria es derivada o informativa. No debe utilizarse para recalcular la DVC productiva.

---

## 8. Calendario operacional

### 8.1 Clave primaria temporal

La clave primaria de cada intervalo es:

```text
intervalo_operacional
=
{yyyymmdd}_{hora_operacional_02d}_{cuarto_hora}
```

Ejemplo:

```text
20260404_25_1
```

La identidad lógica se compone de:

```text
fecha_operacional
hora_operacional
cuarto_hora
```

### 8.2 Reglas

- `cuarto_hora` solo puede ser `1`, `2`, `3` o `4`;
- `hora_operacional` puede tomar valores de `1` a `25` cuando el calendario observado lo requiera;
- no se generan horas sintéticas;
- no se colapsa una hora adicional contra la hora 1 del día siguiente;
- la cantidad de horas del mes se deriva de los intervalos observados y se valida contra el perfil esperado;
- `timestamp_referencia` es auxiliar y puede ser nulo o ambiguo;
- ningún cruce productivo puede depender exclusivamente de un timestamp calendario.

### 8.3 Consolidación horaria

La clave horaria es:

```text
fecha_operacional + hora_operacional
```

`hora_mes_operacional` es un correlativo derivado después de ordenar las horas observadas del mes. No constituye la identidad primaria de la hora.

---

## 9. Energía de retiro

### 9.1 Definición

`E_retiro(i,j)` corresponde a la energía observada en el balance valorizado para el intervalo `i` y barra o clave de retiro `j`.

En la implementación actual, la fuente principal es el campo `medida_3`.

### 9.2 Unidad y signo

```text
Unidad: kWh por intervalo
Signo esperado de retiro: negativo
```

El signo se conserva durante:

- extracción;
- asignación contractual;
- referenciación;
- aplicación de pérdidas;
- construcción de energía en punto de compra.

No se debe invertir el signo antes de la construcción de energía equivalente.

### 9.3 Universo objetivo

Solo se consideran registros que:

- correspondan al tipo de retiro configurado;
- pertenezcan a propietarios o grupos balance incluidos en el maestro de la licitación;
- estén dentro del período procesado;
- tengan clave, barra, tensión, fecha e intervalo válidos.

---

## 10. Factor de asignación contractual

### 10.1 Método directo

Para propietarios definidos con método `DIRECTO`:

```text
F_asig(j,m) = 1
```

### 10.2 Método Asignación DX

Para propietarios definidos con método `ASIGNACION_DX`:

```text
F_asig(j,m)
=
Energía del grupo balance atribuida a
ENEL_GENERACION y códigos CNE 2025/02
/
Energía regulada total del grupo balance
```

Reglas:

- numerador y denominador se calculan con el archivo definitivo del mes;
- el grupo balance se identifica mediante la convención definida en el maestro;
- si el denominador es menor o igual a cero, el cálculo debe fallar o quedar en estado no aprobable;
- el factor debe ser finito;
- factores fuera de un rango razonable deben generar una validación explícita;
- el factor no se recalcula por intervalo: es mensual por propietario o grupo balance.

---

## 11. Energía asignada a la licitación

```text
E_asig(i,j)
=
E_retiro(i,j) × F_asig(j,m)
```

Propiedades:

- unidad: kWh por intervalo;
- conserva el signo del retiro;
- debe conservar `E_retiro` original y `F_asig` para auditoría;
- no se agrega a hora antes de aplicar los factores siguientes.

---

## 12. Factores de referenciación

### 12.1 Función

`FR(j,k)` distribuye la energía atribuible al retiro `j` entre uno o más puntos de compra `k`.

### 12.2 Reglas generales

Para cada barra de retiro homologada:

```text
Σ_k FR(j,k) = 1
```

dentro de la tolerancia definida.

### 12.3 Restricciones específicas

Cuando existan restricciones oficiales de puntos de compra:

1. se identifican los puntos permitidos para la zona;
2. se eliminan las participaciones no permitidas;
3. se reescala el FR habilitado para que la suma final sea 1;
4. se registra el FR original, el FR habilitado y el FR ajustado;
5. si la suma habilitada es cero, el registro no puede valorizarse.

---

## 13. Factores de pérdidas

`FPZ(s,m)` es el factor mensual aplicable al sistema de transmisión zonal asociado a la barra de retiro.

Reglas:

- debe existir un único factor por sistema y mes;
- debe ser numérico, finito y positivo;
- debe provenir de la versión oficial o definitiva aplicable;
- su fuente y hash deben registrarse;
- una corrección de pérdidas obliga a recalcular desde la energía en punto de compra hasta la DVC.

---

## 14. Energía en punto de compra

Para cada intervalo, retiro y punto de compra:

```text
E_pc(i,k,z)
=
E_asig(i,j,z)
× FR_ajustado(j,k,z)
× FPZ(s,m)
```

Propiedades:

- unidad: kWh por intervalo;
- conserva el signo del balance;
- se agrega por `zona + barra_punto_compra + intervalo_operacional`;
- debe conservar la cantidad de filas fuente que contribuyen al agregado;
- la suma por punto de compra debe reconciliar con el detalle de auditoría.

---

## 15. Modulación y energía equivalente

### 15.1 Factor de modulación

Para cada punto de compra:

```text
F_mod(k,z,m) = fm(k,m) / fm_PO(z,m)
```

Donde el punto de oferta es:

```text
Z2 → Alto Jahuel 220 kV
Z3 → Charrúa 220 kV
```

### 15.2 Energía equivalente

```text
Eeq(i,k,z) [MWh]
=
E_pc(i,k,z) [kWh]
× F_mod(k,z,m)
/ -1000
```

La división por `-1000` realiza simultáneamente:

- conversión de kWh a MWh;
- normalización del retiro negativo a energía equivalente positiva.

### 15.3 Semántica

La energía equivalente:

- corresponde exclusivamente a la energía atribuible a la Licitación 2025/02;
- no es la energía total del sistema;
- no es la energía total de la distribuidora;
- no es idéntica a la energía física en el punto de retiro;
- incorpora asignación, pérdidas, referenciación y modulación;
- es la base energética utilizada para valorizar la DVC.

---

## 16. DVC quinceminutal

Para cada intervalo, zona y punto de compra:

```text
DVC(i,k,z) [US$]
=
Eeq(i,k,z) [MWh]
× MAi(i,z) [US$/MWh]
```

Reglas:

- el cruce entre MAi y Eeq se realiza por `zona + intervalo_operacional`;
- el MAi es único por zona e intervalo;
- pueden existir múltiples puntos de compra para la misma zona e intervalo;
- el signo de la DVC sigue el signo del MAi cuando Eeq es positiva;
- no se redondea antes de sumar.

---

## 17. DVC horaria operacional

Para cada hora operacional y zona:

```text
DVC(h,z)
=
Σ_i Σ_k DVC(i,k,z)
```

con `i` perteneciente a la hora operacional `h`.

La energía equivalente horaria es:

```text
Eeq(h,z)
=
Σ_i Σ_k Eeq(i,k,z)
```

El total horario es:

```text
DVC(h,total) = DVC(h,Z2) + DVC(h,Z3)
```

La salida horaria debe contener una fila por hora operacional observada, no una malla fija de 720 horas.

---

## 18. MA horario equivalente

`MAeq(h,z)` es una variable derivada para reporte:

```text
si |Eeq(h,z)| > tolerancia_cero_energia:
    MAeq(h,z) = DVC(h,z) / Eeq(h,z)

si no:
    MAeq(h,z) = null
```

`MAeq`:

- no alimenta el cálculo productivo;
- no reemplaza al MAi de 15 minutos;
- sirve para análisis, conciliación y presentación;
- debe quedar nulo cuando la energía equivalente es cero.

---

## 19. DVC mensual

```text
DVC(m,z) = Σ_h DVC(h,z)
```

```text
DVC(m,total) = DVC(m,Z2) + DVC(m,Z3)
```

Debe cumplirse:

```text
Σ DVC 15min
=
Σ DVC horaria
=
DVC mensual
```

para cada zona y total, dentro de las tolerancias numéricas.

---

## 20. Unidades canónicas

| Variable | Unidad canónica |
|---|---|
| `P0` | US$/MWh |
| `PrecioEnergía` | US$/MWh |
| `CMg` | US$/MWh |
| `PMMe` y límites | US$/MWh |
| `PCi` | US$/MWh |
| `MAi` y `MAeq` | US$/MWh |
| `E_retiro`, `E_asig`, `E_pc` | kWh por intervalo |
| `Eeq` | MWh por intervalo u hora |
| `DVC` | US$ |
| `F_asig`, `FR`, `FPZ`, `fm`, `F_mod` | adimensional |

No se permiten nombres de columnas sin unidad cuando el campo es cuantitativo, salvo identificadores o factores adimensionales inequívocos.

---

## 21. Política numérica y de redondeo

### 21.1 Cálculo contractual

Los parámetros contractuales, índices y precio indexado deberán calcularse con aritmética decimal de alta precisión, con al menos 28 dígitos significativos.

### 21.2 Datos masivos

Los CMg, energías y factores de alto volumen podrán procesarse en precisión binaria de 64 bits siempre que:

- no exista redondeo intermedio de negocio;
- se cumplan las tolerancias de regresión;
- la serialización sea determinística;
- las sumas mensuales se realicen de forma estable.

### 21.3 Redondeo

- no se redondea antes de multiplicar o sumar;
- los archivos técnicos deben conservar al menos 12 decimales cuando corresponda;
- el Excel puede aplicar formato visual sin modificar el valor subyacente;
- los montos oficiales se redondean únicamente en la etapa de presentación definida;
- el manifest debe declarar la política de redondeo utilizada.

---

## 22. Tolerancias de ingeniería

Estas tolerancias son controles de software; no constituyen umbrales regulatorios de materialidad.

| Control | Tolerancia inicial |
|---|---:|
| Horas, intervalos, claves y duplicados | exacta, tolerancia cero |
| `Σ FR_ajustado - 1` | `1e-6` absoluto |
| Precio indexado | `1e-9 US$/MWh` |
| `PCi` y `MAi` por intervalo | `1e-9 US$/MWh` |
| Energía equivalente de regresión | `1e-6 MWh` |
| Identidad DVC por fila | `1e-8 US$` o tolerancia relativa `1e-12` |
| DVC mensual de regresión | `0,01 US$` |
| Cero de energía para `MAeq` | `1e-9 MWh` |

Si una prueba excede una tolerancia, el baseline no se actualiza automáticamente. Se debe investigar y documentar la causa.

---

## 23. Invariantes obligatorios

Todo período aprobable debe satisfacer:

1. existe un único `PrecioEnergía(m)`;
2. `PrecioEnergía(m)` es común a Z2 y Z3;
3. cada zona tiene un único MAi por `intervalo_operacional`;
4. `MAi = PCi - PrecioEnergía`;
5. cada intervalo cae en exactamente una de las cinco bandas;
6. no existen duplicados de la clave operacional en su alcance;
7. la suma final de FR por retiro es 1 dentro de tolerancia;
8. cada sistema utilizado tiene factor de pérdidas;
9. cada punto de compra utilizado tiene factor de modulación;
10. `E_pc` conserva el signo del retiro;
11. `Eeq` aplica la conversión `/ -1000` una sola vez;
12. `DVC = Eeq × MAi`;
13. `DVC Z2 + DVC Z3 = DVC total`;
14. la suma 15min coincide con la horaria y mensual;
15. la cantidad de horas e intervalos coincide con el calendario esperado;
16. todos los artefactos productivos tienen versión de esquema y trazabilidad de corrida.

---

## 24. Datos obligatorios

Antes de ejecutar un período deben existir y validarse:

- configuración contractual vigente;
- serie CPI suficiente para calcular `PrecioEnergía(m)`;
- CMg del período y puntos de oferta;
- balances valorizados Norte y Sur;
- maestro de propietarios objetivo;
- Asignación DX definitiva del mes;
- tablas FR y diccionario de homologación aplicables;
- factores de pérdidas del mes;
- restricciones de puntos de compra aplicables;
- puntos de compra vigentes;
- modulación vigente para todos los puntos de compra;
- perfil o excepción de calendario aplicable.

La ausencia de cualquiera de estos insumos impide una corrida aprobable.

---

## 25. Reglas de error

### 25.1 Errores críticos

Deben detener la ejecución:

- archivo obligatorio inexistente;
- esquema de entrada inválido;
- período del archivo distinto al solicitado;
- ventana CPI incompleta;
- duplicado de clave primaria;
- CMg faltante para un intervalo con energía;
- MAi faltante o duplicado;
- propietario objetivo sin método válido;
- denominador DX no positivo;
- barra sin homologación FR;
- sistema sin pérdidas;
- suma FR final distinta de 1 fuera de tolerancia;
- punto de compra sin modulación;
- `fm_PO` cero o inexistente;
- calendario con intervalos faltantes o duplicados no explicados;
- inconsistencia entre DVC detallada, horaria y mensual;
- salida existente cuando no se ha autorizado sobrescritura o nueva corrida.

### 25.2 Advertencias

Pueden permitir completar la corrida, pero impiden publicación automática hasta ser aceptadas:

- propietario objetivo sin registros en el mes;
- energía equivalente cero en una hora;
- factor fuera del rango histórico esperado;
- variación mensual material no explicada;
- archivo con codificación reparada automáticamente;
- uso de una fuente marcada como preliminar.

### 25.3 Información

No afecta aprobación:

- cantidad de filas leídas;
- duración de etapas;
- número de horas con MA cero;
- cantidad de barras por zona;
- hash de insumos y salidas.

---

## 26. Estados de aprobación

La validación de una corrida deberá producir uno de estos estados:

| Estado | Significado |
|---|---|
| `PASS` | todos los controles críticos aprobados y sin advertencias pendientes |
| `WARNING` | controles críticos aprobados, con advertencias que requieren aceptación explícita |
| `FAIL` | existe al menos un error crítico; la corrida no puede publicarse |

Un resultado `FAIL` no debe generar un paquete oficial publicable.

---

## 27. Baseline de regresión

La referencia económica de enero–junio de 2026 se encuentra en:

```text
tests/golden/2026S1/expected_totals.json
```

Toda modificación que afecte:

- fórmulas;
- tipos numéricos;
- lectura de insumos;
- calendario;
- agregación;
- escritura;
- schemas;

obliga a ejecutar la regresión completa.

El baseline no se modifica para hacer pasar una prueba. Su actualización requiere un dictamen técnico y un Pull Request específico.

---

## 28. Gestión de cambios

Una modificación metodológica requiere:

1. identificar la fuente que justifica el cambio;
2. actualizar esta especificación;
3. crear o modificar un ADR;
4. evaluar el impacto sobre schemas;
5. ejecutar regresión y comparación de resultados;
6. documentar períodos afectados;
7. obtener aprobación técnica;
8. crear una nueva versión según la magnitud del cambio.

Una refactorización interna sin cambio económico no modifica esta especificación, pero debe demostrar paridad con el baseline.

---

## 29. Criterio de conformidad de `v0.4.0`

El motor `v0.4.0` será conforme con esta especificación cuando:

- calcule `PrecioEnergía`, `PCi` y `MAi` en Python;
- implemente exactamente las cinco bandas;
- diferencie semánticamente las variables;
- use calendario operacional como clave temporal;
- produzca schemas versionados;
- cumpla las invariantes;
- reproduzca el baseline 2026S1;
- genere validaciones y manifests suficientes para auditoría;
- no dependa de Excel para el núcleo económico.
