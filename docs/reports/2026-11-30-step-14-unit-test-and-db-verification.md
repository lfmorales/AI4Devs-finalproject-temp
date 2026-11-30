# Paso 14: tests unitarios y verificación de la base de datos

**Fecha:** 2026-11-30
**Change:** `desk-costs` (tareas 14.1 a 14.4)
**Commit probado:** `1ca071d fix(margin): the schedule mode returns to the group's or the agency's scale`
**Rama:** `feature/desk-costs`

## Entorno

- **Backend:** Python 3.12.16. Corre contra un `postgres:16` desechable de nombre propio (PostgreSQL 16.15), que se para al terminar. Los tests derivan de él su base de pruebas y ejecutan `alembic upgrade head`.
- **Frontend y scripts:** Node 24.17.0 (el proyecto pide `>=22`).
- **Base de desarrollo:** la del stack Compose de este worktree, en la revisión `d9b3f5a7c2e4`, la última migración del change. Ningún test la usa; se vigila para comprobarlo.

## 14.1 y 14.3: base de desarrollo antes y después

Recuento y suma de comprobación de las tablas que toca el change, más las de la tarea:
- las tres tablas de costes;
- `applied_rates`, `closed_flight_snapshots`, `month_closings` y `month_closing_batches`;
- las revisiones y los ajustes;
- los periodos de campaña y de línea, donde vive el mes del coste fijo;
- las entregas, los lotes y los usuarios.

La suma es el `md5` del texto de las filas ordenadas por `id`, salvo en `month_closing_batches`, que no tiene `id` y se ordena por el texto de la fila. Las sumas se muestran enmascaradas: los ocho primeros caracteres y los dos últimos. La de una tabla vacía es la del texto vacío, `d41d8cd9…7e`.

El punto de partida no es una base recién sembrada. Es la que dejó el Playwright del grupo 12, ejecutado tras `e2e/scripts/reset-data.sh`: tres meses cerrados con sus filas congeladas, ocho revisiones y un ajuste, sin ningún coste ni excepción.

| Tabla | Filas antes | Filas después | Suma antes | Suma después |
|---|---:|---:|---|---|
| `applied_rates` | 6 | 6 | `4b82851a…ef` | `4b82851a…ef` |
| `closed_flight_snapshots` | 6 | 6 | `72e3e74b…3e` | `72e3e74b…3e` |
| `month_closings` | 3 | 3 | `e9dc10e8…86` | `e9dc10e8…86` |
| `month_closing_batches` | 4 | 4 | `1f144738…e0` | `1f144738…e0` |
| `campaign_period_reviews` | 8 | 8 | `364fba94…ed` | `364fba94…ed` |
| `flight_billing_adjustments` | 1 | 1 | `048a1d03…47` | `048a1d03…47` |
| `campaign_fixed_costs` | 0 | 0 | `d41d8cd9…7e` | `d41d8cd9…7e` |
| `campaign_extra_costs` | 0 | 0 | `d41d8cd9…7e` | `d41d8cd9…7e` |
| `campaign_rebate_exceptions` | 0 | 0 | `d41d8cd9…7e` | `d41d8cd9…7e` |
| `campaign_line_periods` | 28 | 28 | `ee3db713…21` | `ee3db713…21` |
| `campaign_periods` | 28 | 28 | `1c1099d5…c1` | `1c1099d5…c1` |
| `daily_deliveries` | 131 | 131 | `661ad307…47` | `661ad307…47` |
| `ingestion_batches` | 3 | 3 | `cb04e721…bb` | `cb04e721…bb` |
| `users` | 7 | 7 | `05b0d405…b8` | `05b0d405…b8` |
| `alembic_version` | 1 (`d9b3f5a7c2e4`) | 1 (`d9b3f5a7c2e4`) | | |

La salida de las dos capturas es idéntica byte a byte (`cmp`), tomada antes de la primera suite y después de la última. **Los tests no cambiaron nada y no hizo falta restaurar la base.**

## 14.2: ejecuciones

### Primero, los tests de las tareas 1 a 12

Son los 27 ficheros de test del backend nuevos o modificados desde la base del change (`git diff --diff-filter=AM 0fd584b HEAD -- 'backend/tests/**/test_*.py'`), 6 de ellos nuevos:

```
pytest <los 27 ficheros> -q
1416 passed in 393.56s (0:06:33)
```

### Cinco suites, dos ejecuciones de cada una

| Suite | Comando | Ejecución 1 | Ejecución 2 |
|---|---|---|---|
| Backend completo | `pytest -q` (en `backend/`) | 4079 passed, 1 deselected, 0 skipped, 659,20 s | 4079 passed, 1 deselected, 0 skipped, 473,30 s |
| Aceptación de margen (44) | `pytest tests/acceptance tests/api/test_acceptance_closed_month_database.py tests/api/test_acceptance_running_month_database.py -q` | 44 passed, 9,43 s | 44 passed, 9,37 s |
| Vitest con typecheck | `npx vitest run` y `npm run typecheck` (en `frontend/`) | 74 ficheros, 775 passed, 126,03 s; tsc: 0 errores | 74 ficheros, 775 passed, 112,52 s; tsc: 0 errores |
| `node --test` de `e2e/` | `node --test support/*.test.mjs scripts/*.test.mjs` (en `e2e/`) | 48 passed, 0 fail, 0 skipped | 48 passed, 0 fail, 0 skipped |
| `node --test` de la raíz | `node --test scripts/*.test.mjs` | 15 passed, 0 fail, 0 skipped | 15 passed, 0 fail, 0 skipped |

Notas:

- El «1 deselected» es el test marcado `slow`, que `pyproject.toml` excluye por defecto.
- Las dos ejecuciones del backend completo dan los mismos 4079 identificadores, todos `PASSED`. No hay fallos intermitentes en ninguna suite.
- Las 44 de aceptación corren y pasan, aparte y dentro de la suite completa: las hojas privadas que las alimentan están presentes.
- **Una ejecución repetida.** La primera vez, las dos pasadas de aceptación no ejecutaron ningún test («no tests ran»): la lista de ficheros iba en una variable que zsh no parte en palabras. Se repitieron las dos con los ficheros escritos uno a uno, y la base de desarrollo se volvió a capturar después.
- Playwright no se ejecutó aquí: es el paso 16. Su última ejecución, sobre datos limpios en el grupo 12, dio 49 passed.

### Conciliación con la línea base del change de facturación

La línea base es la de `0fd584b`, el archivo de `committed-billing-and-review` y padre del commit de la especificación. Se midió en un worktree temporal de ese commit, con los `node_modules` enlazados para el frontend y el E2E.

| Suite | En `0fd584b` | Ahora | Diferencia |
|---|---:|---:|---:|
| Backend, recogidas | 3436 | 4079 | +643 |
| Aceptación | 43 | 44 | +1: los costes de una campaña mueven solo su margen cerrado (grupo 11) |
| Vitest | 746 | 775 | +29 |
| `node --test` de `e2e/` | 48 | 48 | 0 |
| `node --test` de la raíz | 15 | 15 | 0 |
| E2E (`playwright test --list`) | 49 | 49 | 0: las pruebas de los costes son el paso 16 |

**Los 3436 tests de la base pasan ahora, salvo 3 que cambiaron de nombre**, los tres en el informe del paso 13:

- `test_margin_coherence.py::test_after_closing_a_change_of_schedule_or_platform_rate_…`, ahora `…_schedule_platform_rate_or_extra_rate_…`;
- `test_route_protection.py::test_the_margin_routes_are_the_four_of_this_change`, ahora `…_are_the_eight_of_desk_costs`;
- `test_review_state.py::test_the_causes_of_a_reopening_name_the_withdrawal_and_the_three_edits`, ahora `…_the_three_edits_of_a_flight_and_the_three_costs`.

Así, 3433 se conservan y 646 son nuevos: 3433 + 646 = 4079.

**Vitest, fichero a fichero** (con el reporter JSON en la base y ahora):

| Fichero | Base | Ahora |
|---|---:|---:|
| `tests/unit/features/margin/costs-dialog.test.tsx` | 0 | 12 |
| `tests/unit/features/margin/campaign-costs-tree.test.tsx` | 0 | 9 |
| `tests/unit/app/margin/margin-costs.test.tsx` | 0 | 4 |
| `tests/unit/features/margin/no-arithmetic.test.ts` | 11 | 13 (un caso por fichero de `features/margin`: `CostsDialog.tsx` y `costs-form.ts`) |
| `tests/unit/lib/format/decimal.test.ts` | 12 | 14 (`formatRateAsPercent`) |

Suma: 12 + 9 + 4 + 2 + 2 = **29**. El frontend solo cambia en `f3e3b5d`.

### Backend: recogidas en cada commit del change

Medidas con `pytest --collect-only -q` en cada commit (el `deselected` aparte). El reparto de cada salto sale de comparar las recogidas por fichero entre un commit y el anterior.

| Commit | Recogidas | Δ | De dónde |
|---|---:|---:|---|
| `0fd584b` base | 3436 | | |
| `64aaa99` especificación | 3436 | 0 | |
| `1b52002` rutas declaradas | 3469 | +33 | `test_route_protection.py`: las cuatro rutas, por rol y sin token (grupo 1) |
| `c662064` reparto del coste fijo | 3790 | +321 | `test_fixed_cost.py` +316: 200 y 100 casos con semilla fija de la suma exacta y del céntimo de diferencia, más 16 tests. El módulo nuevo suma 1 a la pureza del dominio, 2 a la integridad del margen y 2 al guardián de la tarifa de plataforma (grupo 2) |
| `5e5c7c5` seis términos | 3818 | +28 | `test_flight_margin.py` +14, `test_priced_flights.py` +10, `test_margin_totals.py` +4 (grupo 3) |
| `5a0bb96` escalón 0 | 3844 | +26 | `test_rebate_engine.py` +13, `test_rebate_counters.py` +6, `test_priced_flights.py` +4, `test_rebate_ladder.py` +3 (grupo 4) |
| `b78d29b` foto con costes | 3860 | +16 | `test_closed_flight.py` +15, `test_margin_repositories.py` +1 (grupo 5) |
| `15d459c` tablas de costes | 3923 | +63 | `test_campaign_costs_migration.py` +56, `test_margin_repositories.py` +7 (grupo 6) |
| `2f42298` cierre con costes | 3949 | +26 | `test_costs_snapshot_migration.py` +21, `test_margin_closing_service.py` +5 (grupo 7) |
| `05bed4f` reapertura | 3979 | +30 | `test_review_causes_migration.py` +18, `test_review_reopening.py` +10, `test_review_state.py` +2 (grupo 8) |
| `12a47d1` escritura y lectura | 4058 | +79 | `test_campaign_costs_endpoint.py` +67; el servicio nuevo suma 10 al guardián de la tarifa de plataforma y 2 a la pureza (grupo 9) |
| `dec3adf` `GET /margin` | 4077 | +19 | `test_margin_endpoint.py` +7, `test_response_schema_descriptions.py` +7, `test_campaign_status_endpoint.py` +4, `test_margin_delivery_change_endpoint.py` +1 (grupo 10) |
| `609bbe5` aceptación | 4078 | +1 | `test_acceptance_closed_month_database.py` +1 (grupo 11) |
| `f3e3b5d` frontend | 4078 | 0 | |
| `97db0a6` informe del paso 13 | 4078 | 0 | cambia tests, no añade |
| `1ca071d` descripción de `schedule` | 4079 | +1 | `test_response_schema_descriptions.py` +1 |

Suma de las diferencias: 4079 − 3436 = **643**.

### mypy

Con el comando de `docs/base-standards.md` §4, sobre los 58 ficheros Python del backend que el change toca (42 modificados y 16 nuevos), comparados con la base en un worktree temporal. Solo se cuentan los errores situados en esos ficheros. Se comparan por fichero y mensaje, sin el número de línea, que se desplaza con cada cambio.

| | En `0fd584b` | Ahora |
|---|---:|---:|
| Errores en los 42 ficheros modificados | 300 | 304 |
| Errores que aparecen ahora y no en la base | | **4** |
| Errores de la base que ya no aparecen | | 0 |
| Errores en los 16 ficheros nuevos | | 1 |

Los cuatro nuevos son `Untyped decorator makes function "…" untyped` en `app/presentation/routers/margin.py`, uno por cada ruta nueva: `get_campaign_costs`, `record_fixed_cost`, `record_extra_cost` y `record_rebate_exception`. El de los ficheros nuevos es el `import-not-found` de `fastapi.testclient` en `test_campaign_costs_endpoint.py`.

Los cinco se deben a que mypy corre sin `fastapi` instalado, y la base ya tiene los mismos:
- el router del margen, en la base, tiene su `import-not-found` y un «untyped decorator» por cada una de sus cuatro rutas;
- cuatro tests de API de la base tienen el mismo `import-not-found` de `fastapi.testclient`.

Ningún error es de tipos del código del change.

## 14.4: estado de la tarea

Los tests de las tareas 1 a 12 y las cinco suites pasan, cada suite dos veces. Cada test de la base pasa o está identificado por su nombre nuevo. Las diferencias con la línea base cuadran test a test y commit a commit. mypy no añade ningún error de tipos en los ficheros del change. La base de desarrollo no cambió. Este informe existe. **El paso 14 queda completo.**
