# Nota metodológica — Granularidad quinceminutal para MA y DVC

## 1. Propósito

Este documento formaliza la decisión metodológica de migrar el núcleo de cálculo del **Mecanismo Especial de Ajuste de Precios (MA)** y de la **Diferencia de Valorización del Contrato (DVC)** desde una lógica horaria basada en promedios hacia una lógica de valorización **quinceminutal**, con consolidación posterior a nivel horario y mensual.

La decisión se adopta para corregir una brecha matemática y económica identificada en la implementación inicial del proyecto, correspondiente a la línea base `v0.1.0`.

---

## 2. Contexto

La implementación inicial del proyecto utiliza como insumo los costos marginales quinceminutales provenientes del balance y los agrega de cuatro en cuatro para construir un costo marginal horario.

Sobre ese costo marginal horario se calcula posteriormente el MA horario y, con ese MA horario, la DVC horaria.

La secuencia conceptual de la metodología inicial es:

```text
CMg 15min
→ CMg horario promedio
→ MA horario
→ DVC horario
→ DVC mensual
```

Esta formulación permitió avanzar en la automatización del proceso y mantener una estructura cercana a la formulación horaria de las Bases. Sin embargo, cuando la información fuente disponible se encuentra a nivel quinceminutal, esta reducción temprana de granularidad puede alterar el resultado económico.

---

## 3. Problema identificado

El problema principal consiste en que la metodología inicial **promedia primero y valoriza después**.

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

La metodología económicamente consistente con insumos quinceminutales debe seguir la secuencia inversa:

```text
MA_h,q = f(CMg_h,q)

DVC_h,q = MA_h,q × Eeq_h,q

DVC_h = suma(DVC_h,q)
```

Es decir, se debe valorizar cada intervalo quinceminutal y agregar después.

---

## 4. Fuente matemática de la brecha

La brecha se explica porque el MA no es una función lineal del CMg.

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

Por ejemplo, en una misma hora puede ocurrir que:

```text
q1: CMg dentro de zona sin ajuste
q2: CMg activa ajuste positivo
q3: CMg activa límite superior
q4: CMg vuelve a zona sin ajuste
```

Un promedio horario puede ocultar esas activaciones parciales, suavizar cruces de umbral o incluso anular ajustes que sí existen a nivel intervalar.

---

## 5. Problema adicional de ponderación económica

La implementación inicial utiliza un promedio simple de los cuatro CMg quinceminutales de la hora.

Eso introduce una segunda fuente de desviación. Aun si el MA fuera lineal, multiplicar un promedio simple de precio por una suma horaria de energía solo sería equivalente si la energía estuviera distribuida uniformemente en los cuatro intervalos de la hora.

En términos económicos, la exposición correcta depende de la coincidencia temporal entre precio, ajuste y energía.

La expresión consistente es:

```text
suma(precio_q × energía_q)
```

no necesariamente:

```text
promedio_simple(precio_q) × suma(energía_q)
```

Un promedio ponderado por energía reduciría parte de esta desviación, pero no corrige la fuente principal del problema: la no linealidad del MA.

Por esta razón, el promedio ponderado no debe ser tratado como solución definitiva. Puede utilizarse como sensibilidad o aproximación intermedia, pero no como metodología productiva final.

---

## 6. Formulación metodológica corregida

La metodología corregida conserva la granularidad fuente hasta completar la valorización económica.

Para cada intervalo quinceminutal `q` dentro de una hora `h`:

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

Y la consolidación mensual corresponde a:

```text
DVC_mes = suma_h(DVC_h)
```

---

## 7. Definición de MA quinceminutal

El **MA quinceminutal** es el valor del mecanismo aplicado directamente al CMg del intervalo de 15 minutos.

Conceptualmente:

```text
MA_15min = f(CMg_15min)
```

El cálculo debe usar las mismas bandas, límites, precios de referencia y reglas contractuales aplicables al mecanismo. La diferencia no está en la función del MA, sino en la granularidad sobre la cual se aplica.

La salida técnica esperada debe permitir identificar, al menos:

```text
fecha
hora
cuarto_hora
zona
barra_oferta
CMg_15min
precio_contractual
PMMe
banda_aplicada
MA_15min
```

---

## 8. Definición de energía equivalente quinceminutal

La **energía equivalente quinceminutal** corresponde a la energía contractual del intervalo, transformada de acuerdo con los factores aplicables del proceso:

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
```

---

## 9. Definición de DVC quinceminutal

La **DVC quinceminutal** corresponde a la valorización del intervalo:

```text
DVC_15min = MA_15min × Eeq_15min
```

La unidad debe ser consistente entre MA y energía. Si el MA está expresado en `US$/MWh`, la energía equivalente debe estar expresada en `MWh` para obtener una DVC en `US$`.

Debe documentarse explícitamente la convención de signo utilizada por el proceso, especialmente si los retiros aparecen originalmente con signo negativo y la valorización requiere corregir o normalizar ese signo.

---

## 10. Definición de DVC horario consolidado

La **DVC horaria consolidada** no debe calcularse directamente desde un CMg horario promedio. Debe obtenerse como suma de las cuatro DVC quinceminutales de la hora.

```text
DVC_h = DVC_h,q1 + DVC_h,q2 + DVC_h,q3 + DVC_h,q4
```

Esta salida horaria es útil para reporte, conciliación y revisión operativa, pero no debe reintroducir una valorización horaria basada en promedios de CMg.

---

## 11. Definición de MA horario equivalente

Cuando se requiera expresar un valor horario en `US$/MWh`, puede calcularse un **MA horario equivalente**.

```text
MAeq_h = DVC_h / Eeq_h
```

Donde:

```text
DVC_h = suma de DVC quinceminutales de la hora
Eeq_h = suma de energía equivalente quinceminutal de la hora
```

Este MA horario equivalente es una variable derivada. Sirve para análisis, comparación, gráficos y revisión de resultados, pero no debe alimentar el cálculo económico.

---

## 12. Tratamiento de energía equivalente nula

Si la energía equivalente horaria es cero, el MA horario equivalente no debe forzarse artificialmente.

Regla recomendada:

```text
si Eeq_h != 0:
    MAeq_h = DVC_h / Eeq_h

si Eeq_h == 0:
    MAeq_h = vacío / null / no_aplica
```

Esta regla evita divisiones por cero y evita reportar un precio equivalente sin exposición energética.

En el resumen y en los manifests debe registrarse la cantidad de horas con energía equivalente nula, si existen.

---

## 13. Alcance normativo y operativo

Las Bases formulan el mecanismo con variables horarias. Sin embargo, si los insumos operativos disponibles para el cálculo se encuentran a resolución quinceminutal, la implementación no queda obligada técnicamente a perder granularidad antes de valorizar.

La interpretación metodológica adoptada es:

```text
La granularidad horaria define el nivel de consolidación y reporte.
La granularidad quinceminutal disponible define el nivel de cálculo económico más robusto.
```

Esta decisión preserva la consistencia económica de los insumos fuente y permite reportar igualmente resultados horarios y mensuales.

Si en el futuro existiera una fuente institucional explícita de CMg horario aplicable directamente a este mecanismo, su uso debería evaluarse documentalmente. Mientras ello no ocurra, la fuente primaria del cálculo debe conservarse a la granularidad disponible del CMg quinceminutal.

---

## 14. Diferencia entre cálculo productivo y salidas de reporte

La metodología corregida distingue entre:

```text
Cálculo productivo:
    MA 15min
    Eeq 15min
    DVC 15min

Salida consolidada:
    DVC horario
    MA horario equivalente
    DVC mensual
```

La salida horaria no debe confundirse con una valorización horaria directa. Debe ser una consolidación posterior de intervalos ya valorizados.

---

## 15. Rol de la metodología legacy

La metodología horaria inicial se conserva como línea base de comparación.

Su propósito es:

* permitir reproducir resultados de `v0.1.0`;
* cuantificar el impacto del cambio metodológico;
* identificar horas donde el promedio horario oculta cambios de banda;
* facilitar explicación técnica a terceros;
* mantener trazabilidad histórica.

No debe considerarse metodología productiva definitiva una vez implementada y validada la metodología quinceminutal.

---

## 16. Criterios de validación

La refactorización debe validarse al menos con los siguientes controles:

1. Comparación de DVC total mensual entre metodología legacy y metodología quinceminutal.
2. Comparación por zona.
3. Comparación por día.
4. Comparación por hora.
5. Identificación de horas con mayor diferencia absoluta.
6. Identificación de horas con mayor diferencia relativa.
7. Identificación de horas con cambio de banda intrahora.
8. Revisión de horas con energía equivalente nula.
9. Verificación de número esperado de intervalos quinceminutales por mes.
10. Revisión de manifests para confirmar granularidad y metodología aplicada.

---

## 17. Métricas mínimas de control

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
```

---

## 18. Criterio de aceptación

La nueva metodología se considera correctamente implementada si:

* el MA se calcula a nivel quinceminutal;
* la energía equivalente se construye a nivel quinceminutal;
* la DVC se valoriza a nivel quinceminutal;
* la DVC horaria se obtiene como suma de DVC quinceminutales;
* el MA horario equivalente se calcula solo como variable derivada;
* los manifests declaran metodología y granularidad;
* la comparación contra la línea base puede reproducirse;
* las diferencias relevantes pueden explicarse por hora, zona y banda.

---

## 19. Conclusión

La brecha metodológica identificada no implica que todos los resultados horarios legacy sean necesariamente incorrectos, pero sí implica que la metodología inicial no garantiza reproducir la valorización económicamente consistente cuando la información fuente se encuentra a resolución quinceminutal.

La corrección recomendada es valorizar primero y agregar después.

La nueva metodología conserva la granularidad quinceminutal para el cálculo del MA y la DVC, y utiliza la consolidación horaria únicamente como etapa posterior de reporte y análisis. Esto permite corregir el sesgo matemático asociado al promedio horario, preservar la trazabilidad de los insumos fuente y profesionalizar el sistema para una implementación operativa robusta.
