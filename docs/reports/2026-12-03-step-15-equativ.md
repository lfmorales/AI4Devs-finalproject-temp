# Paso 15: llamadas reales a Equativ

**Fecha:** 2026-12-03
**Change:** `desk-alerts` (tareas 15.1 y 15.2)
**Commit probado:** `b703f58 feat(screens): show the quality checks, the target margin and the targets and thresholds screen`
**Rama:** `feature/desk-alerts`

Este informe lleva solo el resultado y recuentos. No hay en él ningún identificador de informe, de Deal ni de campaña, ningún nombre de anunciante, ningún importe ni ningún token. Los identificadores reales están en `_material/equativ/sonda-resultado.md`, fuera del repositorio.

## 15.1 Un informe real con `notMeasurableImpressions` para un día pasado

**Permiso.** Pedido antes de la llamada, con las fechas, las métricas, las dimensiones, la base en la que escribe y el plan ante un 403, y concedido de forma explícita para esta llamada y ninguna más.

### Qué se pidió

- **Una sola llamada completa:** un token de cliente (`client_credentials`) y un informe asíncrono (`POST /async-report`) seguido de su espera y de su vista previa.
- **Día:** 2026-11-30 (lunes, completo en UTC): de 2026-11-30T00:00:00Z a 2026-12-01T00:00:00Z, final exclusivo. Zona `Etc/UTC`, caso de uso `RTB`, sin filtros.
- **Dimensiones (3):** `day`, `auctionPackageDealId`, `auctionPackageDealName`.
- **Métricas (9):** `impressions`, `companyCurrencySpend`, `paidBuyerConnectCompanyVendorCostCompanyCurrency`, `paidBuyerConnectThirdPartyVendorCostCompanyCurrency`, `paidBuyerConnectAudienceVendorCostCompanyCurrency`, `clicks`, `viewableImpressions`, `notMeasurableImpressions` y `videoComplete`.

### Cómo se hizo

- Un script local, fuera del repositorio, usa el cliente de producción (`EquativDeliveryClient`) con las credenciales leídas de `equativ.env` dentro del proceso, sin imprimirlas ni pasarlas por la línea de órdenes.
- **No escribe en ninguna base de datos**: ni la de desarrollo ni la de pruebas, y no pasa por la ingesta. En Equativ queda un informe creado, que el cliente no borra, sin programación, sin correo y sin fichero. El enlace de descarga no se pidió.
- Antes de la llamada real se probó el script solo con el Equativ sintético, con el éxito y con un 403 al crear el informe, para comprobar su salida y el enmascarado.
- Comprobación previa sin red: `notMeasurableImpressions` figura en el catálogo local de métricas y está disponible en los mismos casos de uso asíncronos que `viewableImpressions`, `RTB` incluido.

### Resultado

**Correcto.** La llamada tuvo éxito a la primera, sin ningún 403, en 33 segundos.

| Petición (ruta sin identificadores) | Veces | Código |
|---|---|---|
| `POST /oauth2/token` | 1 | 200 |
| `POST /async-report` | 1 | 201 |
| `GET /async-report/{id}/executions` | 2 | 200 |
| `GET /async-report/{id}/preview` | 1 | 200 |

| Recuento sobre las filas devueltas | Filas |
|---|---|
| Filas del informe | 6 |
| Deals distintos | 6 |
| Filas sin Deal atribuido | 0 |
| Con `notMeasurableImpressions` entre 0 y sus impresiones | 6 |
| Fuera de ese rango (más no medibles que impresiones) | 0 |
| Con visibles por encima de medibles | 0 |
| Con ninguna impresión no medible | 6 |
| Con algunas impresiones no medibles | 0 |
| Con todas las impresiones no medibles | 0 |

- **La columna llegó y se leyó.** El cliente exige las nueve métricas y rechaza una columna ausente, vacía o ilegible; ninguna falló.
- **La comprobación se cumple, pero la muestra es corta.** Las seis filas tienen cero impresiones no medibles, de modo que sus impresiones medibles son todas sus impresiones. Este día no ejerce el caso de una fila con impresiones no medibles positivas: lo cubren los tests con el Equativ sintético y lo volverá a mirar la 15.2 sobre meses completos.

## 15.2 Repetir la ingesta de Equativ sobre los meses con flights de Deal en curso

**Aplazada al despliegue. No se ha hecho ninguna llamada.**

- Esta carpeta de trabajo no tiene entorno de desarrollo: no hay contenedores del proyecto `adops360-alerts` ni su volumen de PostgreSQL. Los volúmenes de los otros worktrees no son de esta sesión y no se han tocado.
- Sin flights de Deal reales en curso, la comprobación no demostraría nada: el Deal de los datos de demostración usa un paquete sintético que ningún informe real contiene.
- Al desplegar, en el entorno real, se repetirá la ingesta mes a mes con `--from`/`--to` (un informe por mes; `--date` solo cubre siete días), pidiendo permiso antes de cada mes, y se comprobará en el estado diario que ningún flight de Deal en curso queda en «Sin datos de medición». El procedimiento se escribe en `docs/deploy.md` (tarea 20.3).
