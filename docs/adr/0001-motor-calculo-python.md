# ADR 0001 — Motor de cálculo económico en Python

**Estado:** aceptada para implementación en `v0.4.0`
**Fecha:** 2026-08-05
**Responsable:** Álvaro Arteaga
**Decisores:** equipo técnico del proyecto MA/DVC

---

## Contexto

La versión `v0.3.1` calcula el MA mediante una plantilla Excel. El proceso copia datos quinceminutales a hojas temporales, replica fórmulas, invoca Microsoft Excel mediante COM/PowerShell, fuerza el recálculo y vuelve a leer `PCi` y `MAi`.

La solución permitió obtener resultados correctos, pero presenta limitaciones:

- dependencia exclusiva de Windows y Microsoft Excel;
- dificultad para ejecutar pruebas automáticas y CI;
- riesgo de bloqueo por archivos abiertos;
- dependencia de fórmulas, posiciones de columnas y valores cacheados;
- baja trazabilidad del algoritmo económico dentro del código;
- imposibilidad de instalar y ejecutar el núcleo en un entorno limpio sin Excel;
- ambigüedad semántica, como el campo `precio_contrato_usd_mwh` que en realidad contiene `PCi`.

## Decisión

El núcleo económico de `v0.4.0` se implementará en Python puro y será la única fuente de verdad productiva para:

- ventana y promedio CPI;
- `Index_2(0)`;
- `Index_2(m)`;
- `PrecioEnergía(m)`;
- límites derivados desde PMMe;
- clasificación de las cinco bandas;
- `PCi`;
- `MAi`;
- energía equivalente;
- DVC 15min, horaria y mensual.

Excel se mantendrá para:

- reportes institucionales;
- presentación y revisión humana;
- control independiente opcional durante la transición.

Excel no decidirá el valor productivo ni será requisito para ejecutar el core.

## Reglas de implementación

1. las funciones de dominio serán puras y determinísticas;
2. los parámetros contractuales provendrán de configuración tipada;
3. las fórmulas estarán cubiertas por pruebas de bordes;
4. se exigirá paridad con el golden baseline 2026S1;
5. el reporte Excel recibirá resultados ya calculados;
6. durante la transición podrá existir un control Python-versus-Excel, sin alimentar la salida productiva;
7. la automatización COM quedará aislada en infraestructura opcional y será excluida del núcleo multiplataforma.

## Consecuencias positivas

- cálculo auditable directamente desde el código;
- ejecución en Windows y Linux para el núcleo;
- pruebas unitarias y CI;
- menor fragilidad operacional;
- reducción de conocimiento tácito;
- semántica explícita de `PrecioEnergía`, `PCi` y `MAi`;
- instalación mediante wheel y CLI.

## Consecuencias negativas

- esfuerzo inicial de reimplementación y validación;
- necesidad de probar paridad numérica con seis meses aprobados;
- posible diferencia de precisión respecto de Excel si no se fija una política numérica;
- mantenimiento temporal de dos mecanismos de reporte/control.

## Alternativas consideradas

### Mantener Excel como motor

Rechazada por dependencia, dificultad de pruebas y fragilidad.

### Reescribir todo el proceso en VBA

Rechazada por menor mantenibilidad, pruebas y portabilidad.

### Usar una librería de cálculo de fórmulas Excel

Rechazada como fuente productiva porque mantiene dependencia semántica de la plantilla y no elimina la duplicación de lógica.

## Validación

La decisión se considerará implementada cuando:

```text
ma-dvc run <periodo>
```

pueda calcular el período sin Microsoft Excel y reproduzca el baseline 2026S1 dentro de tolerancias.

## Reversibilidad

La plantilla y el tag `v0.3.1` preservan el motor anterior. Si la nueva implementación no demuestra paridad, no se promoverá a `main`.
