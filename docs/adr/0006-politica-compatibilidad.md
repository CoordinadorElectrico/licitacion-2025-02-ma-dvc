# ADR 0006 — Compatibilidad, deprecación y componentes históricos

**Estado:** aceptada para implementación en `v0.4.0`
**Fecha:** 2026-08-05
**Responsable:** Álvaro Arteaga

---

## Contexto

El repositorio contiene scripts y configuraciones de una metodología horaria anterior, además de una herramienta de comparación utilizada durante la migración hacia la metodología productiva quinceminutal.

Mantener estos componentes junto al flujo productivo genera ruido para terceros y puede sugerir que existen dos metodologías vigentes.

Al mismo tiempo, algunos consumidores pueden depender de nombres y formatos de salida de `v0.3.1`.

## Decisión

### Componentes históricos

La metodología horaria anterior no formará parte del paquete productivo de `v0.4.0`.

Los scripts históricos se eliminarán de `src/.../steps/` después de confirmar que no son dependencias del flujo productivo.

La trazabilidad se conservará mediante:

- tags Git;
- historial de commits;
- `docs/HISTORIAL_METODOLOGICO.md`;
- opcionalmente, herramientas de migración bajo `tools/historical/`, excluidas del wheel y del CLI productivo.

La herramienta `comparar_metodologias_ma_dvc.py` no será un control mensual productivo. Si se conserva, quedará claramente clasificada como herramienta histórica de migración.

### Compatibilidad de salida

El esquema canónico `v0.4.0` será el predeterminado.

Podrá existir un exportador explícito de compatibilidad con `v0.3.1` durante la serie `0.4.x`:

```text
ma-dvc export <periodo> --schema v0.3
```

No se mantendrán aliases históricos dentro del esquema canónico.

### Compatibilidad de CLI

Los scripts directos podrán mantenerse temporalmente como wrappers que:

- emiten una advertencia de deprecación;
- delegan al nuevo dominio;
- no contienen lógica duplicada.

No se expondrán comandos para ejecutar la metodología horaria.

## Período de deprecación

- `v0.4.x`: compatibilidad de exportación v0.3 disponible si se justifica;
- siguiente versión mayor o decisión institucional: retiro de la compatibilidad previa, con anuncio en `CHANGELOG.md`.

## Reglas

1. ningún componente histórico aparece en `ma-dvc --help`;
2. ninguna configuración productiva contiene secciones `legacy` o `comparison`;
3. los paquetes externos no incluyen herramientas históricas salvo solicitud expresa;
4. el golden baseline correcto sustituye a la comparación histórica como control de regresión;
5. todo retiro de compatibilidad se documenta;
6. no se borra ni reescribe el historial Git.

## Consecuencias positivas

- producto más claro para terceros;
- menor riesgo de ejecutar una metodología descartada;
- schemas limpios;
- historia preservada sin contaminar el flujo actual.

## Consecuencias negativas

- consumidores de CSV históricos deberán usar exportador o migrar;
- eliminación de archivos puede requerir coordinación;
- mantenimiento temporal de wrappers.

## Alternativas consideradas

### Conservar todos los scripts en `src`

Rechazada porque confunde el producto y aumenta superficie de mantenimiento.

### Borrar también el historial

Rechazada porque eliminaría trazabilidad y no es necesario.

### No ofrecer compatibilidad de salida

Posible, pero se adopta una ventana controlada para reducir riesgo de adopción.

## Criterio de implementación

La decisión estará completada cuando:

- el CLI solo exponga la metodología productiva;
- los componentes históricos no estén en el wheel;
- la configuración productiva no contenga legacy;
- exista documentación histórica;
- los esquemas de compatibilidad estén probados o formalmente descartados.
