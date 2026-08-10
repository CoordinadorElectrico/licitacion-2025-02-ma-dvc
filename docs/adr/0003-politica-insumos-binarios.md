# ADR 0003 — Política de insumos binarios y datos operativos

- **Estado:** implemented
- **Fecha:** 2026

## Contexto

El proceso usa Excel oficiales, CSV voluminosos, plantillas y outputs. Versionarlo todo haría crecer el repositorio y podría exponer datos restringidos; excluirlo todo impediría reproducir configuración y estructura.

## Decisión

### Se versiona

- código, documentación, schemas y configuración;
- plantillas institucionales necesarias;
- maestros pequeños y referencias estables;
- datasets CPI/modulación con fuente y SHA;
- golden y fixtures sintéticos.

### No se versiona

- `data/raw`, `data/staging`, `data/processed`;
- `inputs/monthly`;
- `runs`, publicaciones y paquetes generados;
- reportes, logs, caches y respaldos;
- credenciales o datos personales.

### Control

- manifests y SHA-256 por corrida;
- snapshots o referencias verificadas;
- paquete externo sin raw;
- inventario de hashes para replicadores autorizados.

## Consecuencias

- repositorio liviano y compartible;
- datos operativos gestionados por canales institucionales;
- replicación completa requiere acceso autorizado a inputs;
- toda corrección de referencia debe actualizar contenido, fuente y hash.
