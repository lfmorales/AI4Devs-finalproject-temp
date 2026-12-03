# Paso 17: pruebas unitarias, comparaciones aleatorias y estado de la base de desarrollo

**Fecha:** 2026-12-03
**Change:** `desk-alerts` (tareas 17.1 a 17.4, con las ejecuciones de las tareas 6.2, 7.5, 9.3 y 13.1)
**Commit probado:** `c2c9744 test(review): review the tests whose meaning changed and keep the quality evaluation free of floats`
**Base del change:** `c51bed4 chore(openspec): archive desk-costs`, el padre del commit de la especificación `bc15d6b`
**Rama:** `feature/desk-alerts`
**Stack:** el de desarrollo de esta carpeta de trabajo (proyecto `adops360-alerts`: base de datos, backend, frontend y nginx, los cuatro en marcha). Alembic está en la cabeza, `b8e2d4f6a1c3`, que es la única de la rama.

Las pruebas **no usan** la base del stack. Corren contra un PostgreSQL desechable aparte y derivan de él una base `…_test` (la configuración de las pruebas se niega a usar cualquier otra). Por eso este informe puede comprobar que la base de desarrollo queda igual.

Este informe no lleva rutas locales, identificadores de informes ni de Deals reales, nombres de anunciantes ni tokens.

## 17.1 La línea base de la base de desarrollo

Recuentos exactos antes de las pruebas, con una huella md5 del contenido de cinco tablas, ordenado por clave primaria, para detectar una fila cambiada que mantenga el recuento:

| Tabla | Filas antes | Filas después |
|---|---|---|
| `formats` | 4 | 4 |
| `target_margin_settings` | 3 | 3 |
| `quality_threshold_settings` | 5 | 5 |
| `campaign_measurement_settings` | 0 | 0 |
| `applied_rates` | 0 | 0 |
| `closed_flight_snapshots` | 0 | 0 |
| `month_closings` | 0 | 0 |
| `campaign_period_reviews` | 0 | 0 |
| `daily_deliveries` | 102 | 102 |
| `ingestion_batches` | 3 | 3 |

- Las tres filas de `target_margin_settings` y las cinco de `quality_threshold_settings` son los **ocho valores por defecto** que inserta la migración. Las 102 entregas y los tres lotes son de los datos de demostración. No hay ningún cierre ni ninguna marca de medición.
- Revisión de Alembic de la base: `b8e2d4f6a1c3`, antes y después. Bases del servidor: `adops360` y `postgres`, antes y después.

## 17.2 Las ejecuciones

Todas en serie, contra el PostgreSQL desechable, sobre `c2c9744`.

| Ejecución | Resultado | Fallos | Duración |
|---|---|---|---|
| Pruebas de los grupos 1 a 14, backend (31 ficheros de test nuevos o modificados) | 1.449 pasan | 0 | 193,5 s |
| Pruebas de los grupos 1 a 14, frontend (13 ficheros) | 200 pasan | 0 | 11,5 s |
| Suite completa del backend (`pytest`) | **4.672 pasan**, 1 deseleccionado (el marcado `slow`) | 0 | 512,0 s |
| Aceptación: `tests/acceptance` y las dos de base de datos, con las hojas privadas presentes | 45 pasan, **0 saltadas** | 0 | 9,3 s |
| Suite completa del frontend (Vitest) | **855 pasan** (78 ficheros) | 0 | 52,4 s |
| Typecheck del frontend (`tsc --noEmit`) | 0 errores | | |
| `node --test` sobre los cuatro ficheros de `e2e/` | 48 de 48 | 0 | 3,6 s |

### Comparadas test a test, no por totales

| Comparación | Antes | Después | Eliminados | Añadidos | Resultado distinto |
|---|---|---|---|---|---|
| Backend: base `c51bed4` contra `c2c9744` | 4.080 | 4.672 | 5 | 597 | 0 |
| Frontend: base contra `c2c9744` | 776 | 855 | 4 | 83 | 0 |
| Backend: la ejecución del paso 16 contra esta, mismo código (determinismo) | 4.672 | 4.672 | 0 | 0 | 0 |
| Frontend: ídem | 855 | 855 | 0 | 0 | 0 |

- Los 5 eliminados del backend y los 4 del frontend son los reescritos a propósito del informe del paso 16; todos tienen sustituto.
- Cada test de las ejecuciones dirigidas y de la aceptación está en la completa con el mismo resultado.
- Repetir la ejecución completa sobre el mismo código da exactamente el mismo conjunto y los mismos resultados: no hay tests inestables.

### mypy sobre los 79 ficheros Python que tocó el change

26 nuevos y 53 que ya existían en la base. El comando es el de `docs/base-standards.md` §4, desde `backend/`, y los errores se comparan por texto, sin los números de línea. Las notas «See https://…» de mypy cambian de fichero de una ejecución a otra y no cuentan.

| | Errores |
|---|---|
| Base (53 ficheros) | 395 |
| `c2c9744` (79 ficheros) | 403 |
| Solo en `c2c9744` | 12 |
| Solo en la base | 4 |

Los **12 solo de `c2c9744`** no son errores nuevos del código:

- **8 en `app/presentation/routers/targets.py`**, que es un fichero nuevo: 1 `import-not-found` de `fastapi` y 7 `untyped-decorator`, uno por ruta. Es el problema del entorno de siempre: `fastapi` no se resuelve con ese comando, y todos los demás routers de la base (`users.py`, `masters.py`…) llevan los mismos errores.
- **2 en `scripts/seed_margin_demo.py`**, que el change **no tocó**. Con mypy sobre ese fichero solo, en la base, salen idénticos (líneas 241 y 265). Entran ahora porque el test nuevo `test_channel_family_coverage.py` lo importa.
- **2 `import-not-found` de `fastapi.testclient`** en dos ficheros de test nuevos de la API, el mismo error que ya llevan `test_margin_endpoint.py`, `test_campaign_status_endpoint.py` y `test_route_protection.py` en la base.

Los **4 solo de la base** son los de `test_margin_endpoint.py` que se corrigieron al tipar `_walk` (3 `no-untyped-call` y 1 `no-untyped-def`).

## 17.3 Volver a mirar la base

- **Base de desarrollo:** los diez recuentos, las cinco huellas, la revisión de Alembic y las bases del servidor son **idénticos** a los de antes. No hubo nada que restaurar.
- **Base de tests:** los recuentos de las diez tablas coinciden con los de una base recién migrada (`target_margin_settings` 3 y `quality_threshold_settings` 5, los valores por defecto de la migración, y todas las demás 0). Las pruebas no dejaron ninguna fila.

## Las comparaciones aleatorias contra `HEAD`

Cada una compara el árbol de trabajo del grupo con el `HEAD` de entonces, campo a campo, con una semilla fija, y una mutación deliberada que debe hacerla fallar. Todas usan solo lo que `HEAD` y el árbol de trabajo comparten, así que las dos partes sacan los mismos datos de la misma semilla. Los generadores incluyen cifras redondas para forzar empates exactos de redondeo.

### Tarea 6.2: los totales de línea y de campaña

`HEAD` de entonces: `6b7c85e`. Compara `MarginTotals` de cada línea y de cada campaña, sacados de vuelos aleatorios.

- **Semilla 20261201.** 30.000 campañas, 75.123 líneas y 150.140 vuelos: **105.123 totales** (75.123 de línea y 30.000 de campaña).

| Ejecución | Resultado |
|---|---|
| Sin mutación | 0 totales distintos |
| Mutación 1: `margin_percentage` redondeado a la par | **63 distintos**, solo `margin_pct`. El primero: `65.35` en `HEAD` y `65.34` con la mutación |
| Mutación 2: cada importe del vuelo redondeado a la par | **5.669 distintos**: `margin` 5.559, `rebate` 2.873, `media_cost` 2.841, `contracted_revenue` 112, `revenue` 68, `margin_pct` 61, `gross_revenue` 50, `platform_cost` 14, `extra_cost` 2. El primero: `media_cost` `10759.72` contra `10759.71` |
| Revertida | 0 totales distintos |

La herramienta sale con código 0 cuando coincide y 1 cuando no; las dos mutadas dieron 1.

### Tarea 7.5: los vuelos valorados y cerrados

`HEAD` de entonces: `4b15b46`. Valora cada vuelo con `price_flights` y lo cierra con el repositorio real de `applied_rates`, sobre una sesión que solo recoge lo que se escribiría; serializa cada `PricedFlight` y cada fila, columna a columna. Los campos nuevos (objetivo, procedencia y marca de medición) quedan fuera de la comparación con `HEAD` y se comprueban aparte, contra el vuelo ya valorado.

- **Semilla 20261202.** 6.000 campañas, 11.885 líneas y 23.734 vuelos, todos valorados y cerrados (14.572 con objetivo y 2.278 de una campaña de medición): 53.750 filas.
- **Comparados campo a campo:** `PricedFlight` 23.734, `applied_rates` 23.734, `closed_flight_snapshots` 23.734 y `applied_rate_brackets` 6.282.

| Ejecución | Contra `HEAD` | Lo congelado contra el vuelo ya valorado |
|---|---|---|
| Sin mutación | 0 distintos en las cuatro | 0 de 23.734 |
| Mutación 1: coste de plataforma redondeado a la par | **2.187 vuelos distintos**: `PricedFlight.margin` 2.187, y en la instantánea `margin` 2.187 y `platform_cost` 2.187. `applied_rates` 0 | 0 de 23.734 |
| Mutación 2: el cierre congela siempre la procedencia `default` | 0 distintos (los campos nuevos quedan fuera de esta comparación) | **8.430 de 23.734 distintos** |
| Revertida | 0 distintos en las cuatro | 0 de 23.734 |

Sin ningún marcador provisional: `git grep --untracked -n "TODO(desk-alerts" -- backend` no imprime nada.

### Tarea 9.3: `GET /margin`

`HEAD` de entonces: `8540574`. Lee periodos aleatorios por `GET /margin` sobre campañas con cifras redondas y compara el cuerpo entero, campo a campo, con los campos nuevos quitados. Además, una **recomputación independiente** de los campos nuevos, que no importa nada de `app/` (solo `json`, `sys` y `decimal`) y toma lo que estaba en vigor en cada momento de un fichero que escribe el generador, no de la respuesta.

Primera cadena, con el objetivo de la tarea (redondeo del margen):

- **Semilla 20261205.** 100 campañas, 4.000 periodos y 274.787 vuelos devueltos: **20.754.826 valores** comparados con `HEAD` y 3.534.702 en la recomputación.

| Ejecución | Contra `HEAD` | Recomputación independiente |
|---|---|---|
| Sin mutación | 0 periodos distintos | 0 distintos |
| Mutación 1: `margin_pct` redondeado a la par | **1.098 periodos distintos**: `margin_pct` de vuelo 1.917 y de línea 1.917. El primero: `69.65` contra `69.64` | **7.697 distintos** |
| Mutación 2: un vuelo sin ingreso se evalúa | El servidor cae con `DivisionUndefined` (0/0 en el objetivo ponderado) | Parcial: 105 valores, 0 distintos |
| Revertidas | 0 periodos distintos | 0 distintos |

Esta cadena sustituyó a otras dos que se descartaron: el generador no producía vuelos sin ingreso ni empates de redondeo y la recomputación no revisaba `margin_before_platform_cost_pct`, de modo que las mutaciones salían sin diferencias. Tampoco mostró una diferencia de valores con la mutación 2, que solo hizo caer el servidor.

Segunda cadena, con dos mutaciones que dan **valores distintos** y no caídas, y la recomputación ampliada al estado de cada vuelo, la procedencia, el objetivo ponderado y los recuentos de cada nivel:

- **Semilla 20261206.** 100 campañas, 4.000 periodos y 278.676 vuelos devueltos: **20.480.812 valores** comparados con `HEAD` y 4.391.959 en la recomputación. Con objetivos de defecto, de campaña y de línea y marcas de medición, cambiados antes de cada cierre y después del último.

| Ejecución | Contra `HEAD` | Recomputación independiente |
|---|---|---|
| Sin mutación | 0 periodos distintos | 0 distintos |
| Mutación 1: un vuelo con volumen insuficiente se cuenta como evaluado | 0 (solo toca campos nuevos) | **168.561 distintos**. Por ejemplo, una línea con `target_evaluated_count` 1 donde se esperaba 0 |
| Mutación 2: el cierre congela siempre la procedencia `default` | 0 (solo toca campos nuevos) | **88.773 distintos**. Por ejemplo, el vuelo 316 con `default` donde se esperaba `campaign` |
| Revertidas | 0 periodos distintos | 0 distintos |

Los ficheros se restauraron en cada ejecución (`restored: True`). Cada cadena duró 699 s y 726 s.

## Tarea 13.1: aceptación contra las hojas privadas

Medida sobre `7cb847c` y repetida hoy sobre `c2c9744`, con las hojas privadas presentes (7.089 y 7.794 bytes):

- `tests/acceptance` (mes cerrado y mes en curso, contra las hojas) y las dos de base de datos, `test_acceptance_closed_month_database.py` y `test_acceptance_running_month_database.py`: **45 pasan, 0 saltadas, 0 fallan** (hoy, 9,3 s).
- Frente a la última ejecución de `HEAD` entonces: los mismos 44 con el mismo resultado, más el de la 13.2. **Ningún valor esperado se movió**, como era de esperar, porque el objetivo no añade ninguna cifra.

## Las salidas

Las salidas completas de cada ejecución de este informe (pytest, Vitest, `tsc`, `node --test` y mypy, de la base y de `c2c9744`) y los volcados de las comparaciones aleatorias se conservan fuera del repositorio. Las cifras de las comparaciones de la 6.2 y la 7.5 se recalcularon con las herramientas de diferencias sobre las salidas guardadas de aquellas ejecuciones, y coinciden con las que se mostraron entonces.
