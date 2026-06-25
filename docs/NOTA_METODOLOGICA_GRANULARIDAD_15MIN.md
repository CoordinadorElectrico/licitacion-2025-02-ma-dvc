# Nota metodológica — Granularidad quinceminutal, calendario operacional y DVC

## 1. Propósito

Este documento formaliza la decisión metodológica de migrar el núcleo de cálculo del Mecanismo Especial de Ajuste de Precios, MA, y de la Diferencia de Valorización del Contrato, DVC, desde una lógica horaria basada en promedios hacia una lógica de valorización quinceminutal, con consolidación posterior a nivel horario operacional y mensual.

La decisión corrige una brecha matemática y económica identificada en la implementación inicial `v0.1.0`, y se complementa en `v0.3.0` con el uso explícito de calendario operacional para soportar meses con cambio de hora.

---

## 2. Versiones metodológicas

```text
v0.1.0: metodología horaria legacy.
v0.2.0: valorización 15min y consolidación posterior.
v0.3.0: valorización 15min con calendario operacional.
````

La versión productiva vigente es:

```text
v0.3.0
```

---

## 3. Contexto

La implementación inicial usa como insumo los costos marginales quinceminutales y los agrega de cuatro en cuatro para construir un costo marginal horario.

Sobre ese costo marginal horario se calcula posteriormente el MA horario y, con ese MA horario, la DVC horaria.

Secuencia conceptual de la metodología inicial:

```text
CMg 15min
→ CMg horario promedio
→ MA horario
→ DVC horario
→ DVC mensual
```

Esta formulación permitió avanzar en la automatización del proceso y mantener una estructura cercana a una lectura horaria. Sin embargo, cuando la información fuente disponible está a nivel quinceminutal, la reducción temprana de granularidad puede alterar el resultado económico.

---

## 4. Problema identificado

El problema principal consiste en que la metodología inicial promedia primero y valoriza después.

Para una hora `h`, la metodología legacy puede representarse como:

```text
CMg_h = promedio(CMg_h,q)

MA_h = f(CMg_h)

DVC_h = MA_h × Eeq_h
```

Donde:

```text
h      = hora
q      = intervalo quinceminutal dentro de la hora
CMg    = costo marginal
f(.)   = función de cálculo del MA
Eeq    = energía equivalente contractual
DVC    = diferencia de valorización del contrato
```

La metodología económicamente consistente con insumos quinceminutales sigue la secuencia inversa:

```text
MA_h,q = f(CMg_h,q)

DVC_h,q = MA_h,q × Eeq_h,q

DVC_h = suma(DVC_h,q)
```

Es decir:

```text
valorizar primero y agregar después
```

---

## 5. Fuente matemática de la brecha

La brecha existe porque el MA no es una función lineal del CMg.

En general, no se cumple:

```text
f(promedio(CMg_h,q)) = promedio(f(CMg_h,q))
```

Y tampoco se cumple:

```text
f(promedio(CMg_h,q)) × suma(Eeq_h,q)
=
suma(f(CMg_h,q) × Eeq_h,q)
```

La diferencia se vuelve especialmente relevante cuando, dentro de una misma hora, los cuatro intervalos quinceminutales caen en tramos distintos del mecanismo.

Ejemplo:

```text
q1: CMg dentro de zona sin ajuste
q2: CMg activa ajuste positivo
q3: CMg activa límite superior
q4: CMg vuelve a zona sin ajuste
```

Un promedio horario puede ocultar activaciones parciales, suavizar cruces de umbral o anular ajustes que sí existen a nivel intervalar.

---

## 6. Problema adicional de ponderación económica

La implementación inicial utiliza un promedio simple de los cuatro CMg quinceminutales de la hora.

Eso introduce una segunda fuente de desviación. Aun si el MA fuera lineal, multiplicar un promedio simple de precio por una suma horaria de energía solo sería equivalente si la energía estuviera distribuida uniformemente en los cuatro intervalos.

La exposición económica correcta depende de la coincidencia temporal entre precio, ajuste y energía:

```text
suma(precio_q × energía_q)
```

no necesariamente:

```text
promedio_simple(precio_q) × suma(energía_q)
```

Un promedio ponderado por energía reduciría parte de esta desviación, pero no corrige la fuente principal: la no linealidad del MA.

Por esta razón, el promedio ponderado no debe tratarse como solución definitiva. Puede usarse como sensibilidad, pero no como metodología productiva.

---

## 7. Formulación metodológica corregida

Para cada intervalo quinceminutal `q` dentro de una hora operacional `h`:

```text
MA_h,q = f(CMg_h,q)
```

Luego se construye la energía equivalente del contrato en el mismo intervalo:

```text
Eeq_h,q = energía contractual equivalente en el intervalo h,q
```

Y se calcula la DVC quinceminutal:

```text
DVC_h,q = MA_h,q × Eeq_h,q
```

La consolidación horaria se realiza después:

```text
DVC_h = suma_q(DVC_h,q)
```

La consolidación mensual corresponde a:

```text
DVC_mes = suma_h(DVC_h)
```

---

## 8. Calendario operacional

La metodología `v0.3.0` agrega un elemento esencial: el calendario operacional.

La clave de intervalo no es el timestamp calendario. La clave es:

```text
intervalo_operacional = fecha_operacional + hora_operacional + cuarto_hora
```

Representación:

```text
{yyyymmdd}_{hora_operacional_02d}_{cuarto_hora}
```

Ejemplo:

```text
20260404_25_1
```

Esta clave permite representar intervalos que no tienen una correspondencia civil simple o que podrían colapsar si se usa solo timestamp.

---

## 9. Tratamiento de timestamp

`timestamp_intervalo` y `timestamp_referencia` son campos auxiliares.

No deben usarse para:

```text
cruzar MAi con energía
deduplicar intervalos
consolidar DVC horario
comparar metodologías
```

La política correcta es:

```text
Cruce 15min: zona + intervalo_operacional
Consolidación horaria: fecha_operacional + hora_operacional
Consolidación mensual: suma de horas operacionales observadas
```

---

## 10. Hora 25

En días con una hora operacional adicional, como abril 2026, puede existir:

```text
fecha_operacional = 2026-04-04
hora_operacional = 25
```

Esta hora pertenece al día operacional `2026-04-04`.

No debe confundirse con:

```text
fecha_operacional = 2026-04-05
hora_operacional = 1
```

Ejemplo de intervalos distintos:

```text
20260404_25_1
20260405_01_1
```

Si se usa un timestamp calendario como clave, existe riesgo de colapsar o duplicar incorrectamente intervalos. Por eso el cálculo productivo debe usar `intervalo_operacional`.

---

## 11. Hora faltante

En días con una hora operacional faltante, como septiembre 2026, el día puede tener solo 23 horas operacionales.

Según la regla configurada para 2026:

```text
2026-09-06 no contiene hora_operacional 1
```

El sistema no debe generar una hora sintética para completar 24 horas.

La ausencia de una hora operacional debe tratarse como parte del calendario, no como dato faltante a imputar.

---

## 12. Definición de MA quinceminutal

El MA quinceminutal es el valor del mecanismo aplicado directamente al CMg del intervalo de 15 minutos.

Conceptualmente:

```text
MA_15min = f(CMg_15min)
```

La salida técnica debe permitir identificar:

```text
fecha_operacional
hora_operacional
cuarto_hora
intervalo_operacional
zona
barra_oferta
CMg_15min
precio_contractual
PMMe
banda_aplicada
MA_15min
```

---

## 13. Definición de energía equivalente quinceminutal

La energía equivalente quinceminutal corresponde a la energía contractual del intervalo, transformada con los factores aplicables:

```text
retiro 15min
→ asignación contractual
→ referenciación
→ pérdidas
→ punto de compra
→ modulación
→ energía equivalente 15min
```

La energía equivalente debe mantener trazabilidad suficiente para reconstruir:

```text
barra de retiro
tensión de retiro
clave
propietario
zona
factor de asignación
FR
factor de pérdidas
barra de punto de compra
factor de modulación
energía equivalente
intervalo_operacional
```

---

## 14. Definición de DVC quinceminutal

La DVC quinceminutal corresponde a la valorización del intervalo:

```text
DVC_15min = MA_15min × Eeq_15min
```

Si el MA está expresado en `US$/MWh`, la energía equivalente debe estar expresada en `MWh` para obtener una DVC en `US$`.

Debe documentarse explícitamente la convención de signo, especialmente si los retiros aparecen originalmente con signo negativo.

---

## 15. Definición de DVC horario operacional consolidado

La DVC horaria consolidada no debe calcularse directamente desde un CMg horario promedio.

Debe obtenerse como suma de las DVC quinceminutales de la hora operacional:

```text
DVC_h = DVC_h,q1 + DVC_h,q2 + DVC_h,q3 + DVC_h,q4
```

La clave horaria es:

```text
fecha_operacional + hora_operacional
```

La cantidad de horas del mes es data-driven:

```text
744, 720, 672, 721, 719, según el mes y el calendario operacional.
```

---

## 16. Definición de MA horario equivalente

Cuando se requiera expresar un valor horario en `US$/MWh`, puede calcularse un MA horario equivalente:

```text
MAeq_h = DVC_h / Eeq_h
```

Donde:

```text
DVC_h = suma de DVC quinceminutales de la hora operacional
Eeq_h = suma de energía equivalente quinceminutal de la hora operacional
```

Este MA horario equivalente es una variable derivada. Sirve para análisis, comparación, gráficos y revisión, pero no debe alimentar el cálculo económico.

---

## 17. Energía equivalente nula

Si la energía equivalente horaria es cero, el MA horario equivalente no debe forzarse artificialmente.

Regla:

```text
si Eeq_h != 0:
    MAeq_h = DVC_h / Eeq_h

si Eeq_h == 0:
    MAeq_h = vacío / null / no_aplica
```

Esta regla evita divisiones por cero y evita reportar un precio equivalente sin exposición energética.

---

## 18. Convención de signo

La energía se mantiene en kWh con el signo del balance.

La valorización DVC usa:

```text
energia_eq_mwh = energia_pto_compra_kwh * (fm_k / fm_po_zona) / -1000
DVC_15min = energia_eq_mwh * MAi_15min
```

Esta convención debe quedar explícita en el manifest del DVC.

---

## 19. Alcance normativo y operativo

La granularidad horaria puede definir el nivel de consolidación y reporte. Sin embargo, si los insumos operativos disponibles se encuentran a resolución quinceminutal, el cálculo económico más robusto consiste en conservar esa granularidad hasta completar la valorización.

Interpretación metodológica adoptada:

```text
La granularidad horaria define el nivel de reporte.
La granularidad quinceminutal disponible define el nivel de cálculo económico.
El calendario operacional define la clave de alineación temporal.
```

---

## 20. Diferencia entre cálculo productivo y salidas de reporte

La metodología distingue entre:

```text
Cálculo productivo:
    MA 15min
    Eeq 15min
    DVC 15min

Salida consolidada:
    DVC horario operacional
    MA horario equivalente
    DVC mensual
```

La salida horaria no debe confundirse con una valorización horaria directa.

---

## 21. Rol de la metodología legacy

La metodología horaria inicial se conserva como línea base de comparación.

Su propósito es:

* reproducir resultados de `v0.1.0`;
* cuantificar el impacto del cambio metodológico;
* identificar horas donde el promedio horario oculta cambios de banda;
* facilitar explicación técnica;
* mantener trazabilidad histórica.

No debe alimentar el cálculo productivo mensual.

---

## 22. Criterios de validación

La implementación debe validarse con controles mínimos:

1. MA calculado a nivel quinceminutal.
2. Energía equivalente construida a nivel quinceminutal.
3. DVC valorizada a nivel quinceminutal.
4. Cruce por `zona + intervalo_operacional`.
5. DVC horario consolidado por `fecha_operacional + hora_operacional`.
6. Número de intervalos quinceminutales esperado por zona.
7. Número de horas operacionales esperado por mes.
8. Días con 23, 24 o 25 horas correctamente clasificados.
9. Manifests con calendario operacional.
10. Comparación contra baseline, cuando exista.

---

## 23. Métricas mínimas de control

Los archivos de comparación deben reportar, como mínimo:

```text
DVC_total_legacy
DVC_total_15min
delta_DVC_total
delta_DVC_total_pct

DVC_z2_legacy
DVC_z2_15min
delta_DVC_z2

DVC_z3_legacy
DVC_z3_15min
delta_DVC_z3

max_delta_horario_abs
p95_delta_horario_abs
horas_con_delta
horas_con_cambio_banda_intrahora
horas_con_energia_equivalente_cero
horas_operacionales_observadas
day_hour_distribution
```

---

## 24. Criterio de aceptación

La metodología `v0.3.0` se considera correctamente implementada si:

* el MA se calcula a nivel quinceminutal;
* la energía equivalente se construye a nivel quinceminutal;
* la DVC se valoriza a nivel quinceminutal;
* la DVC horaria se obtiene como suma de DVC quinceminutales;
* el MA horario equivalente se calcula solo como variable derivada;
* `intervalo_operacional` es la clave primaria 15min;
* `timestamp_intervalo` no se usa como clave de cálculo;
* abril conserva la hora 25;
* septiembre no crea la hora faltante;
* los manifests declaran metodología, granularidad y calendario operacional;
* la comparación contra línea base puede reproducirse.

---

## 25. Conclusión

La brecha metodológica identificada no implica que todos los resultados horarios legacy sean necesariamente incorrectos, pero sí implica que la metodología inicial no garantiza reproducir la valorización económicamente consistente cuando la información fuente se encuentra a resolución quinceminutal.

La corrección recomendada es:

```text
valorizar primero y agregar después
```

La extensión operacional recomendada es:

```text
alinear por intervalo_operacional y no por timestamp calendario
```

La metodología `v0.3.0` conserva la granularidad quinceminutal para el cálculo del MA y la DVC, usa calendario operacional para tratar correctamente días de 23, 24 o 25 horas, y utiliza la consolidación horaria únicamente como etapa posterior de reporte y análisis.
