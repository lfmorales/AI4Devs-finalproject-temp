# Paso 16: revisión de los tests cuyo significado cambió

**Fecha:** 2026-12-03
**Change:** `desk-alerts` (tarea 16.1)
**Commit revisado:** `0a3aa4c docs(equativ): record the real check of notMeasurableImpressions and defer the repeated ingestion to the deployment`, más la única edición de este paso (`test_margin_model_integrity.py`)
**Rama:** `feature/desk-alerts`

## Qué se revisó

Todos los tests que el change tocó, desde su base (`c51bed4`, el padre del commit de la especificación `bc15d6b`, 17 commits):

```
git diff --name-status c51bed4 HEAD -- backend/tests frontend/tests e2e
```

**54 ficheros**: 18 nuevos (12 de backend y 6 de frontend) y 36 modificados (26 de backend y 10 de frontend), **ninguno en `e2e/`**. Los nuevos prueban comportamiento nuevo y se revisaron en el grupo que los creó, con su rojo y sus mutaciones. Esta revisión se centra en los modificados.

Para no depender de la memoria, la lista de lo ya existente que cambió se sacó con un script: para cada fichero modificado, cada hunk con líneas borradas, o con líneas añadidas dentro del cuerpo de un test o de un constructor, se asigna al test o constructor que lo contiene en la versión de la base. Da **81** tests y constructores en **33** ficheros. Los otros tres modificados (`test_campaign_status_endpoint.py`, `test_load_masters_validation.py`, `test_run_ingestion.py`) solo tienen añadidos. Cada uno de los 81 se leyó en su diff.

Lo que mueve a los tests existentes es cuatro cosas, todas de interfaz y de significado, ninguna de cifras:

1. **El objetivo no añade ninguna cifra.** `price_flights` recibe los ajustes (`alert_settings`) como tercer argumento y el servicio del margen recibe su repositorio. Ninguna cifra esperada de ningún test cambió.
2. **Equativ lee `notMeasurableImpressions`.** Nueve métricas en lugar de ocho, y las impresiones medibles son las impresiones menos las no medibles, no cero.
3. **Una fila del estado diario lleva `measurement_campaign`, `quality_checks` y `quality_flag`**, y el vuelo del estado, canal, tipo de formato y sumas de calidad.
4. **La navegación tiene un séptimo enlace**, «Objetivos y umbrales», para `operations` y `finance`.

## Los ficheros que nombra la tarea

| Fichero | Qué cambió | Razón |
|---|---|---|
| `test_equativ_delivery_client.py` | Tres tests se reescribieron. `…_the_three_dimensions_and_the_eight_metrics_with_no_filter` pasa a `…_the_nine_metrics_…`, con `len(METRICS) == 9`. `test_equativ_reports_no_media_cost_no_measurable_impressions_and_no_ots` fijaba `measurable_impressions == 0` y pasa a `…_and_no_ots_and_with_no_not_measurable_impressions_all_are_measurable`, con `medibles == impresiones == 61628`. `test_a_missing_column_fails_naming_it` se parametriza por `videoComplete` y `notMeasurableImpressions`. | Es **el único test que fijaba cero medibles para Equativ**; los demás que citan impresiones medibles son de Adform o genéricos. Se añadieron 12 tests nuevos (la métrica pedida, 60.000 de 61.628, el exceso, la columna ausente o ilegible). |
| Estado diario: `test_campaign_status_service.py` | El constructor `_figures()` acepta los ocho campos nuevos (canal, tipo de formato, cuatro sumas, días inconsistentes) y `_rows()` pasa el repositorio de ajustes con los valores iniciales. | `FlightDeliveryFigures` y `CampaignStatusService` los exigen, sin valor por defecto en el dominio: los valores por defecto viven en el test. |
| Estado diario: tests que fijaban el orden y los campos de una fila | **Nada.** Los de orden (`…rows_with_a_flag_come_first_then_agency_campaign_and_line`) y los de campos (`…no_field_of_the_response_is_a_cost_figure`, `…each_of_the_four_roles…`) siguen siendo ciertos tal como están. | Los de orden tienen filas sin aviso de calidad (su canal no tiene familia o sus impresiones no llegan a 5.000), así que no los afecta que el aviso de calidad ordene. Los de campos comprueban campos con nombre y palabras de dinero, no el diccionario entero; los campos nuevos no contienen ninguna. El orden con aviso de calidad y los campos nuevos tienen sus tests propios (grupo 12). |
| `test_route_protection.py` | La matriz `ACCESS_MATRIX` gana las siete rutas de `/targets`: las dos lecturas para `operations` y `finance` y las cinco escrituras para `operations`. `test_the_routes_found_are_the_ones_the_application_publishes` pasa a exigirlas. Se añadió `test_the_targets_routes_are_the_seven_of_desk_alerts`. | Las rutas son nuevas. **Las rutas de `/margin` no cambian**: ni su matriz ni su test. |
| `test_response_schema_descriptions.py` | Se añaden 23 descripciones nuevas, cada una con sus palabras obligatorias. Dos casos parametrizados cambian de número, `…extra_cost_difference-words13` a `-words27` y `…RebateExceptionRequest-mode-words14` a `-words28`, porque se insertaron antes en la lista. | Los campos nuevos de `/margin` y del estado diario. Ninguna descripción antigua cambia. |
| `test_margin_totals.py` | **Solo añadidos**: el objetivo ponderado de la línea, la campaña y los totales (`total_flight_targets`, `total_target_levels`) con su propiedad de aleatorios. Ningún test antiguo cambia. | `MarginTotals`, `total_flights` y `total_lines` **no cambian** por diseño: el objetivo ponderado vive en `TargetTotals`. |
| Constructores | `PricedFlight`: `_priced()` de `test_closed_flight.py` pasa `INITIAL_DISPLAY_TARGET` y `measurement_campaign=False`. `FlightDeliveryFigures`: `_figures()` de `test_campaign_status_service.py`, arriba. **`FrozenRates` y `MarginTotals` no se construyen a mano en ningún test**, así que no hay constructor que ajustar. En el frontend, `tests/helpers/margin-data.ts` (`totals()`, `flight()`, `campaign()`) y los cuatro constructores de filas del estado diario (con `NO_QUALITY`, de `tests/helpers/status-data.ts`). | Los campos nuevos son obligatorios y sin valor por defecto en los tipos. |

## Los demás modificados

| Fichero | Qué cambió | Razón |
|---|---|---|
| `test_priced_flights.py` (27 tests), `test_closed_flight.py` (`_priced_from`), `test_zero_sale.py` (2), `tests/acceptance/closed_month_sheet.py` y `running_month_sheet.py`, `test_margin_repositories.py` (`_freeze` y otros 2), `test_margin_closing_service.py` (`_read_margin`, `spy`, `read` y `test_pending_close_figures_are_the_figures_closing_freezes`), `test_margin_query_delivery_metric.py` (`_report`) | La llamada a `price_flights` incluye `INITIAL_ALERT_SETTINGS`; el servicio del margen recibe `SqlAlchemyAlertSettingsRepository`. | **Solo la firma.** No cambia ninguna cifra esperada. Las hojas de aceptación siguen dando los mismos valores. |
| `test_margin_model_integrity.py` | `alert_settings` y `target_margin` entran en `MARGIN_MODULES`, de modo que les alcanzan «sin coma flotante» y «sin ramas por canal». Los objetos de valor de los ajustes (`alert_settings_values`) nombran los canales del catálogo para derivar la familia, así que entran **solo** en la lista sin coma flotante y no en la de «sin ramas por canal». | Significado que cambia: la regla de las ramas por canal tiene una excepción documentada y acotada. |
| `tests/fixtures/master_data.py` | `formats (name, kind)`: `Banner` y `Native` son `display` y `Video` es `video`. | Todo formato tiene tipo. |
| `test_load_masters.py` | `test_the_example_file_of_the_repository_loads` pasa de 1 a **2** formatos nuevos (se añadió `Video`) y afirma el tipo de cada uno. | El fichero de ejemplo lleva ahora un formato de vídeo. |
| `test_seed_dev_data.py` | Importa `FormatRecord`. Se añadió el test de los tipos del seed. | Los formatos del seed llevan tipo. |
| `test_migration_schema_sync.py` | La lista de tablas incluye `target_margin_settings`, `quality_threshold_settings` y `campaign_measurement_settings`. | Las tres tablas nuevas. |
| `tests/fixtures/delivery_data.py` | `insert_delivery()` acepta `clicks`, `measurable_impressions`, `viewable_impressions` y `video_completions`, con 0 por defecto. Se añadió `put_line_on_channel()`. | Los tests de calidad necesitan entregas con esas cifras. Los llamantes antiguos no cambian. |
| `tests/fixtures/fake_equativ.py` | `package_row()` acepta `not_measurable` (por defecto 0) y `METRICS` incluye la métrica nueva. | El Equativ sintético informa la métrica. |
| `test_acceptance_closed_month_database.py`, `test_margin_endpoint.py`, `test_sqlalchemy_campaign_status_repository.py` | Importes nuevos; `_walk` de `test_margin_endpoint.py` pasa a llevar tipos. | Solo añadidos de este change y un tipado. |
| Frontend: `margin-page.test.tsx` | `labels a flight with a negative margin 'Margen negativo' and a flight without a price 'Sin venta'` fijaba el texto **exacto** de la celda «Avisos», incluida la vacía. Pasa a «contiene» y «no contiene» sobre esos dos avisos. | La celda lleva ahora el objetivo y el margen sin coste de plataforma. La intención del test (qué avisos salen) no cambia. |
| Frontend: `navigation-by-profile.test.tsx` (4 casos), `navigation-by-roles.test.tsx`, `navigation.test.tsx` | Las listas de enlaces esperadas incluyen «Objetivos y umbrales» para `operations` y `finance`, y el recuento pasa de 6 a 7. Los 4 casos parametrizados de `navigation-by-profile` cambian de título, porque el título lleva la lista. | El séptimo enlace. |
| Frontend: `status-carryover`, `status-page`, `status-states`, `status-and-exceptions` | Los constructores de fila incluyen `NO_QUALITY`. | Los tres campos nuevos de la fila son obligatorios. |
| Frontend: `no-arithmetic.test.ts` | Vigila también `features/targets`, `lib/api/targets.ts`, `lib/format/setting-source.ts` y `features/status/messages.ts`. | Los porcentajes nuevos se muestran como los devuelve la API. |

## Cambiado en esta revisión

- **`test_margin_model_integrity.py`**: `quality` entra en `FLOAT_FREE_MODULES`. Hasta ahora la regla «todo en `Decimal`» de la evaluación de calidad la guardaba solo un test de propiedad sobre cuentas aleatorias; la comprobación estática (sin `float`, sin `//`, sin `**`) no la alcanzaba. Se añade un caso parametrizado y se probaron tres mutaciones de `quality.py`: una constante flotante, un `float()` y una división entera. Las tres se detectan.

## Falsos positivos de la extracción

Salen en la lista de «tocados» y no cambiaron: `test_a_row_without_a_package_is_unattributed` (un hunk contiguo, el del test siguiente), `test_the_routes_found_are_the_ones_the_application_publishes` y `test_the_current_margin_is_described_as_informative` (los cambió la tabla o la lista de parámetros de arriba) y las filas `<module>` (solo importes).

## Conciliación completa, base contra HEAD

Test a test, no por totales, con una ejecución de la base (`c51bed4`, en un worktree temporal) y otra del árbol de trabajo, cada una en serie:

| Suite | Base | HEAD | Eliminados | Añadidos | Resultado distinto |
|---|---|---|---|---|---|
| Backend (`pytest`) | 4.080 pasan | 4.672 pasan | 5 | 597 | 0 |
| Frontend (Vitest) | 776 pasan | 855 pasan | 4 | 83 | 0 |
| Typecheck (`tsc --noEmit`) | 0 errores | 0 errores | | | |
| `node --test` (cuatro ficheros de `e2e/`) | 48 de 48 | 48 de 48 | | | |

Los 5 eliminados del backend son los reescritos a propósito de arriba: 2 ids renumerados de `test_response_schema_descriptions` y 3 de `test_equativ_delivery_client`. Los 4 del frontend son los casos parametrizados de `navigation-by-profile`. **Ninguno se perdió: todos tienen su sustituto.** 4.080 − 5 + 597 = 4.672 y 776 − 4 + 83 = 855.

`node --test` necesita las dependencias de `e2e/`, que esta carpeta no tenía instaladas: `campaigns.test.mjs` fallaba con `Cannot find package '@playwright/test'`, igual en la base que en HEAD. Se resolvió clonando `e2e/node_modules` de otra copia con el mismo `package-lock.json`.

Las salidas completas de cada ejecución se conservan fuera del repositorio para el informe del paso 17.
