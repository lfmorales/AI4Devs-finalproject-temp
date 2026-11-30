# Paso 13: revisión de los tests cuyo significado cambió

**Fecha:** 2026-11-30
**Change:** `desk-costs` (tarea 13.1)
**Commit revisado:** `f3e3b5d feat(margin): show and record the costs of a campaign on the margin screen`
**Rama:** `feature/desk-costs`

## Qué se revisó

Todos los tests que el change tocó, desde su base (`0fd584b`, el padre del commit de la especificación `64aaa99`):

```
git diff --name-status 0fd584b HEAD -- backend/tests frontend/tests e2e
```

**32 ficheros**: 10 nuevos y 22 modificados, ninguno en `e2e/`. Los nuevos prueban comportamiento nuevo y se revisaron en el grupo que los creó, con su rojo. Esta revisión se centra en los modificados y en los que la tarea nombra aunque el change no los tocara.

La regla que los mueve: **el margen tiene seis términos**, `ingreso − coste de medios − extraprima − coste de plataforma − coste extra − coste fijo`. Con coste extra y coste fijo 0 da las mismas cifras que antes. Por eso casi ningún test existente cambió de cifra: el change añade campos y casos, y solo cambian de significado los que contaban términos, enumeraban escalones o causas, o fijaban la forma de una respuesta.

Para cada modificado se miraron primero sus líneas borradas (`git diff -U0 0fd584b HEAD -- <fichero> | grep '^-[^-]'`). Una aserción que cambia de cifra o de sentido aparece ahí; un test nuevo, no.

## Los ficheros que nombra la tarea

| Fichero | Qué cambió | Razón |
|---|---|---|
| `test_flight_margin.py` | `test_each_amount_is_rounded_exactly_once` y `test_a_running_flight_also_rounds_each_amount_exactly_once` cuentan **6** redondeos, antes 5. Se añadieron 14 tests del coste extra y el coste fijo. | El coste extra se redondea una vez. El coste fijo no se redondea: es una parte en céntimos enteros del reparto, y el comentario del test lo dice. Es el único cambio de cifra de una aserción existente en el dominio. |
| `test_closed_flight.py` | `check_closed_delivery(snapshot, FROZEN_RATE, current)` pasa a `check_closed_delivery(snapshot, current, platform_rate=…, extra_rate=…)` en 21 llamadas, sin cambiar ninguna cifra esperada. Se añadieron los casos de la foto con costes y de la diferencia de coste extra. | La comprobación necesita la tarifa extra congelada. Las dos tarifas van por nombre para que no se puedan confundir. Las fotos anteriores al change se leen con 0 y sin excepción: lo prueba el grupo 5. |
| `test_margin_coherence.py` | **Cambiado en esta revisión.** El escenario tiene coste fijo en julio (1.000,00 €, repartido 333,33 / 666,67) y en agosto (200,00 €), y una tarifa extra de 0,10 € (600,00, 1.200,00 y 600,00 €). `AMOUNTS` compara los seis términos y no cinco. El test principal comprueba que los costes del escenario no son cero y que la tarifa extra congelada es la que se leía. `test_after_closing_a_change_of_schedule_or_platform_rate_…` pasa a llamarse `…_schedule_platform_rate_or_extra_rate_…` y registra también una tarifa extra nueva tras el cierre. | Lo que el fichero prueba, que lo leído antes de cerrar es lo que el cierre congela y que un mes cerrado no se mueve, debía cubrir los dos términos nuevos por HTTP. Con costes 0 los comparaba, pero no podía ver una diferencia. Ver «Mutaciones». |
| `test_margin_end_to_end.py` | **Nada.** | Prueba el ejemplo de la especificación, que no tiene costes, y sus cinco importes siguen siendo los mismos. El mismo vuelo con 350,00 € de coste extra y su coste fijo en cada nivel está en `test_margin_endpoint.py::test_the_worked_flight_reports_its_extra_cost_and_its_fixed_cost_at_every_level`. Repetirlo aquí no añade nada. |
| `test_rebate_ladder.py` | El constructor del vuelo pasa a `rebate_flight()` (`tests/fixtures/rebate_inputs.py`). Se añadieron tres tests del escalón 0. | `RebateFlight.exception` es obligatorio y sin valor por defecto, como se decidió en el grupo 4: el ayudante pone `None` y el código de producción siempre lo da. Ningún escalón existente cambió. |
| Las migraciones que fijan `(1, 2, 3, 4, 5, 6, 8)` | **Nada** en los tests de migraciones anteriores. | La lista solo aparece en la migración original (`439b6b8481f8`) y en la nueva (`c7a2e4f6b8d1`, `_LADDER_BEFORE` y `_LADDER_AFTER`). Ningún test anterior la fija. `test_margin_schema.py::test_the_ladder_step_and_zero_reason_are_constrained` sigue rechazando el 7, que sigue fuera. El 0 y su regla, `(ladder_step = 0) = (excepción no nula)`, los prueba `test_costs_snapshot_migration.py`: subida, bajada y filas que ya existían. |
| `test_review_state.py` | `test_the_causes_of_a_reopening_name_the_withdrawal_and_the_three_edits` pasa a `…_the_three_edits_of_a_flight_and_the_three_costs`, con siete causas. La propiedad `is_an_edit` pasa a llamarse `names_a_flight`, con dos tests: solo las tres ediciones de un vuelo nombran un vuelo, y los tres costes de una campaña no. | Las tres causas nuevas (`fixed_cost`, `extra_cost`, `rebate_exception`) también son ediciones, pero de la campaña: no nombran un vuelo. Con el nombre antiguo, el test habría afirmado que no son ediciones. |
| `test_route_protection.py` | La matriz tiene las cuatro rutas nuevas. `test_the_margin_routes_are_the_four_of_this_change` pasa a `…_are_the_eight_of_desk_costs`. Se añadió un test: escribe solo `operations`; leen `operations` y `finance`. | Las rutas nuevas. El nombre antiguo decía «cuatro» y quedaba falso. |
| `test_response_schema_descriptions.py` | Siete descripciones nuevas, cada una con sus palabras obligatorias. Ninguna antigua cambia. | Los campos nuevos de la respuesta (grupo 10). |
| Constructores | `tests/fixtures/flight_inputs.py`: `flight_economics()` y `flight_facts()` aceptan los campos nuevos, con 0, `None` y mes sin cerrar por defecto. Su docstring se ordenó en esta revisión: una frase había quedado partida y fuera del ancho. `tests/fixtures/rebate_inputs.py` (nuevo): `rebate_flight()` y `flight_rebate()`. `frontend/tests/helpers/margin-data.ts`: valores por defecto de los campos nuevos («0.00», «0.000000», `null`) y los constructores de los costes. | Ningún constructor cambia una cifra por defecto que un test existente leyera: con costes 0 el margen es el mismo. |

## Los demás modificados

| Fichero | Qué cambió | Razón |
|---|---|---|
| `test_margin_totals.py` | Solo añadidos: los totales suman los dos costes. | |
| `test_margin_model_integrity.py` | `fixed_cost` entra en la lista de módulos del margen. | Así le alcanzan las comprobaciones de ese fichero: sin coma flotante y sin ramas por canal. |
| `test_priced_flights.py`, `test_rebate_counters.py`, `test_rebate_engine.py`, `test_margin_repositories.py`, `tests/scripts/test_seed_dev_data.py` | `RebateFlight(…)` pasa a `rebate_flight(…)` e imports nuevos. Ninguna cifra cambia. Se añadieron los casos del reparto, el escalón 0, el contador con y sin excepción, y la lectura y escritura de las filas nuevas. | El campo obligatorio de la excepción. |
| `test_margin_closing_service.py` y `test_margin_delivery_change_endpoint.py` | Las comparaciones exactas de la comprobación tras el cierre incluyen `extra_cost_difference` 0,00. En la respuesta HTTP también la incluye el vuelo objetivo, cuyas diferencias de facturación son null. | La comprobación tiene un campo más. Son comparaciones de objeto entero, así que el campo tenía que aparecer. En un vuelo objetivo es 0 y no null porque la comprobación la calcula para cualquier vuelo: cualquiera puede tener tarifa extra. La especificación (`design.md`, «`ClosedDeliveryCheck` gains `extra_cost_difference`») no distingue clases de vuelo. |
| `test_campaign_status_endpoint.py` | Solo añadidos: ninguna respuesta del estado diario lleva costes ni excepción. | |
| `test_acceptance_closed_month_database.py` | El cuerpo del fixture pasa a `_close_the_month(…, before_review=None)`, y un test nuevo registra los costes antes de la revisión. | Las 43 de aceptación existentes no cambian: llaman al fixture igual que antes. |
| `test_migration_schema_sync.py` | Las tres tablas nuevas, en la lista de tablas que el modelo y las migraciones deben describir igual. | |
| `test_margin_schema.py` | **Cambiado en esta revisión.** La comprobación de que ninguna columna de las tablas del margen es de coma flotante incluye `campaign_fixed_costs`, `campaign_extra_costs` y `campaign_rebate_exceptions`. | `test_campaign_costs_migration.py` ya lo comprueba, pero sobre la base que su propia migración deja. Esta es la red común del margen, ampliada igual que en el change anterior: pasa sin cambiar código, y un nombre mal escrito haría fallar `get_columns`. |
| `frontend/tests/unit/lib/format/decimal.test.ts` | Solo añadidos: `formatRateAsPercent`. | |

En el frontend ningún test existente cambió: las columnas «Coste extra» y «Coste fijo» aparecen solo en una línea con costes, y los datos por defecto no los tienen. En `e2e/` no hay cambios. Su tipo `FlightMargin` declara solo lo que leen las specs; los flujos de costes son la tarea 16.

## Mutaciones

Los dos cambios de esta revisión pasaron a la primera, porque prueban comportamiento que ya existía. Para ver que detectan algo, se aplicaron dos mutaciones a `sqlalchemy_margin_repositories.py` y se restauró el fichero después de cada una:

| Mutación | `test_margin_coherence.py` de esta revisión | El de `HEAD` |
|---|---|---|
| La foto se guarda con coste fijo 0,00 (`fixed_cost=Decimal("0.00")` en el registro de la foto) | 2 fallan: el principal y `…closing_july_alone…` | 6 pasan: no la ve |
| El vuelo cerrado lee la tarifa extra vigente y no la congelada (`values["extra_rate"]` en lugar de `values["frozen_extra_rate"]`) | 1 falla: `…_or_extra_rate_does_not_move_the_closed_months` | 3 fallan, pero porque su escenario no tiene tarifa y la vigente es `None`, no porque vea la fuga |

## Verificación

En una PostgreSQL 16 desechable (`--rm`, parada al terminar), con los tres ficheros de esta revisión:

| Comprobación | Resultado |
|---|---|
| Suite completa del backend | 4078 pasan, 1 deseleccionado (el marcado `slow`, que `addopts` excluye), en 12 min 16 s |
| IDs frente a un worktree de `HEAD` | Los 4078 coinciden uno a uno, salvo el test renombrado de `test_margin_coherence.py` |
| Aceptación (las 43 de antes y la del grupo 11) | 44 pasan en `HEAD` y 44 aquí, iguales test por test, con las hojas privadas copiadas al worktree de `HEAD` |
| mypy de los tres ficheros, frente a `HEAD` | Los mismos errores, uno a uno: 83 en el grafo de imports y ninguno nuevo. Un `type: ignore` de más que había puesto se quitó |
| Repetición con la versión final | El `type: ignore` y el docstring se cambiaron con la suite ya en marcha: son solo texto, y `tests/domain`, `test_margin_coherence.py` y `test_margin_schema.py` se repitieron después (1654 pasan) |
| Frontend | Ningún cambio en esta revisión. En el grupo 12: Vitest 775 y typecheck limpio |
