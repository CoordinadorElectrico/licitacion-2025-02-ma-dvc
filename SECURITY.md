# Política de seguridad

## Versiones con soporte

| Versión | Estado |
|---|---|
| `0.5.1` | release vigente para uso autorizado |
| `0.4.10` | release anterior; correcciones críticas según evaluación |
| `0.3.1` | baseline histórico de regresión |
| anteriores | sin soporte activo |

La rama `main` y el tag `v0.5.0` identifican la release vigente. La rama `dev` continúa como línea de integración.

## Reportar una vulnerabilidad

No abra un issue público ni incluya datos operativos, credenciales, rutas internas o detalles explotables en un canal abierto.

Reporte privadamente al responsable técnico identificado en [`AUTHORS.md`](AUTHORS.md) o mediante el canal privado del repositorio que el Coordinador Eléctrico Nacional determine.

Incluya, cuando sea seguro:

```text
versión o commit
componente afectado
impacto estimado
pasos mínimos de reproducción
logs sanitizados
prueba de concepto no destructiva
mitigación conocida
```

No adjunte inputs mensuales reales salvo autorización expresa.

## Proceso de respuesta

1. acuse de recibo;
2. clasificación de severidad y alcance;
3. reproducción en entorno controlado;
4. mitigación temporal cuando corresponda;
5. corrección con tests de regresión;
6. revisión de impactos económicos y de integridad;
7. release coordinada;
8. comunicación a destinatarios afectados.

Los plazos y canales institucionales definitivos deben aprobarse antes de una publicación abierta.

## Alcance de seguridad

Se consideran relevantes:

- path traversal o extracción ZIP insegura;
- inclusión de secretos, datos brutos o rutas personales;
- manipulación de manifests o hashes;
- mutación de corridas/publicaciones;
- ejecución de comandos no controlados;
- dependencias vulnerables;
- bypass de gates de publicación;
- corrupción silenciosa de resultados;
- denegación de servicio por archivos o ZIP maliciosos.

Una diferencia metodológica o de datos se gestiona como incidente técnico/metodológico, aunque no sea una vulnerabilidad clásica.

## Divulgación

No se divulgarán detalles explotables antes de que exista una corrección o mitigación razonable. La publicación de un advisory requiere autorización institucional.

## Secretos y datos

Nunca incluya en Git, PR, logs públicos o issues:

```text
tokens
claves privadas
credenciales
.env
balances mensuales
CMg o inputs restringidos
resultados preliminares no autorizados
rutas personales completas
```

El repositorio usa pre-commit y verificaciones del paquete, pero esos controles no reemplazan la revisión humana.
