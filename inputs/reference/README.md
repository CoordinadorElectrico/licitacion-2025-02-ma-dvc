# Datos oficiales de referencia

Esta carpeta contiene datasets pequeños, versionados y trazables que forman parte de la configuración productiva de la Licitación 2025/02.

## Principios

- Cada dataset tiene un identificador, una fuente y un SHA-256 registrado en `config/references/`.
- Los archivos no se reemplazan silenciosamente.
- Una corrección oficial debe generar un cambio explícito de contenido, hash y documentación.
- Los períodos de vigencia se administran en configuración tipada.
- Los insumos mensuales operativos continúan fuera de Git.

## Contenido

```text
cpi/cpi_cne.csv
modulation/modulacion_energia__ds_20t_2025.csv
modulation/modulacion_energia__ds_4t_2026.csv
```

El CPI contiene únicamente observaciones publicadas. No se agregan filas futuras vacías.
