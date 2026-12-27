# Rediseño de `saj_local_web`: diseño y fases

Documento de traspaso entre chats. Cada fase se hace en un chat nuevo, en orden.
Al terminar una fase se marca aquí su estado y se anota lo que cambie del diseño.

El protocolo del inversor está en [REFERENCIA_INVERSOR.md](REFERENCIA_INVERSOR.md).

## Decisiones del propietario

- Lo más moderno posible: Home Assistant **2026.12.3** (la instalada), Python 3.14.
- **Todo dentro de la integración**: sin PyPI, sin librería aparte, `requirements: []`.
- Nivel platino como objetivo, sin ser oficial. Irá a GitHub (`mactron254`) con HACS.
- Comportamiento nocturno recomendado (tabla más abajo): aprobado.
- Trabajo por fases, cada una en un chat nuevo, usando `/graphify`.
- No crear el repositorio, ni hacer commit, push o release, sin permiso expreso.
- `Mi integracion /` (con espacio final) es la versión original: **no tocarla**.
- Logotipo: el de SAJ (2026-12-26). Se probó un dibujo propio y se descartó.
- Nada privado en el código, las pruebas o los documentos: ni número de serie, ni IP,
  ni MAC, ni nombre de la WiFi.

## Reglas de API (HA 2026.12.3)

- `probatio` en lugar de `voluptuous`; contraseñas con `probatio.Secret(CONF_PASSWORD)`.
- `async_setup_entry`, `async_unload_entry` y `async_migrate_entry` devuelven `None`
  (devolver booleanos está en desuso). Descarga con
  `hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)`.
- `type SajConfigEntry = ConfigEntry[SajCoordinator]` y `entry.runtime_data`.
- `AddConfigEntryEntitiesCallback`, `@override` de `typing`, `PARALLEL_UPDATES = 0`.
- `UpdateFailedUnreachable` cuando no responde, `UpdateFailed` para respuestas malas,
  siempre con `translation_domain` / `translation_key`.
- `aiohttp.encode_basic_auth()` en la cabecera (`BasicAuth` está en desuso) y
  `ClientTimeout`. Sesión con `async_get_clientsession(hass)`.
- Sol: `homeassistant.helpers.sun.get_astral_observer` + `astral.sun.elevation`.
- Dispositivos: `dr.async_get(hass).async_get_or_create_from_info(...)`,
  `async_get_device_by_identifier(...)`.
- Textos solo en `translations/en.json` y `translations/es.json`, completos y sin
  `[%key:...%]`. **No** usar `strings.json` en integraciones personalizadas.
- Logotipo en `custom_components/saj_local_web/brand/`. HA lo sirve desde ahí.
- Pruebas con el paquete oficial `pytest-homeassistant[bluetooth]==2026.12.3`
  (sin el extra se instala un `habluetooth` incompatible y fallan todas).
  `pytest-homeassistant-custom-component` está retirado y roto. Configuración:
  `asyncio_mode = "auto"`, `addopts = "-p no:respx"`, `pythonpath = ["."]`.
- `hassfest` (validador oficial), siempre sobre una copia sin `__pycache__`. Clon parcial de
  `home-assistant/core` en la etiqueta `2026.12.3` con las carpetas `homeassistant`,
  `script` y `packages/hassfest`, un entorno con HA más `tqdm`, `pipdeptree` y `ruff` en las
  versiones de `requirements_test*.txt`, y desde el clon:
  `PYTHONPATH=packages/hassfest python -m script.hassfest --action validate --integration-path <copia>`.
- Referencia de estilo: integraciones platino `sofar` (inversor que se duerme) y
  `powerfox_local` (HTTP local) de esa misma etiqueta.

## Fallos de la versión original que hay que corregir

1. `today_generated` con `TOTAL` sin `last_reset`: a medianoche HA resta lo producido.
2. Cualquier corte de conexión se trata como noche: ceros falsos a mediodía.
3. El identificador del dispositivo cambia si HA arranca de noche.
4. Textos solo en `strings.json`, que HA no lee en integraciones personalizadas.
5. ID único = IP, y se crea la entrada aunque el inversor no responda.
6. Un contador que baje un instante (al despertar) se contaría como energía nueva.

## Arquitectura

```text
custom_components/saj_local_web/
  __init__.py       alta, baja, migración v1 -> v2, borrado del almacén
  api.py            cliente HTTP asíncrono (sin importar nada de homeassistant)
  models.py         dataclasses y lectura de las respuestas (sin homeassistant)
  faults.py         tabla de averías y categorías (sin homeassistant)
  exceptions.py     errores del cliente (sin homeassistant)
  counters.py       filtro que protege los contadores (sin homeassistant)
  const.py  coordinator.py  entity.py  sensor.py  event.py
  config_flow.py  diagnostics.py  icons.json  manifest.json
  quality_scale.yaml  translations/{en,es}.json  brand/*.png
```

### Cliente y modelos

- `SajClient(session, host, username=None, password=None)`, solo GET, tiempo máximo
  10 s y un `asyncio.Lock` para no lanzar peticiones simultáneas.
- Excepciones: `SajError` > `SajConnectionError` (no responde), `SajAuthError`
  (401/403), `SajResponseError` (responde algo inválido) > `SajNotFoundError` (404).
- `parse_status`: exactamente 35 campos y estado numérico; si no, `SajResponseError`.
  `65535` = canal inexistente, se omite. Valores fuera de rango, se omiten.
  Si lo de hoy supera al total, se descarta el registro entero.
- Potencia por entrada solar calculada: `pvN_power = V x A`.
- `parse_info`: serie obligatoria y con formato válido (una página HTML no cuela).
- `parse_wifi`: señal (dBm) y MAC. Nunca guardar ni registrar el nombre de la WiFi.
- `parse_faults`: une entradas separadas 60 s o menos en una sola avería.
- `normalize_host`: acepta `192.0.2.10`, `http://192.0.2.10/`, `host:puerto`.

#### Concretado en la fase 1

- Los errores están en `exceptions.py`, porque los usan `api.py` y `models.py`. Se añade
  `SajNotFoundError` (404) para el caso "`info.php` no existe, se continúa".
- Métodos: `get_status()`, `get_info()`, `get_wifi()` y `get_faults()` (solo la página 1).
- `SajStatus.values` es un diccionario con las claves antiguas más `pvN_power`; lo que
  no existe o es imposible no está en él. `running_state` vale `None` si el número no se
  conoce. `sleeping` no está en `RunningState`: el inversor nunca lo envía.
- `info.php` y `wifi.php` también exigen su número exacto de campos (16 y 18): el
  inversor no anuncia la longitud y una serie cortada parecería otro inversor.
- Avería: `time` es la hora de la **primera** entrada del grupo, sin zona horaria. Así no
  cambia si se lee entre las dos entradas duplicadas. La lista va de nueva a antigua.
- Categoría de una avería con varios códigos, por prioridad: `insulation`,
  `residual_current`, `grid_outage`, `grid_voltage`, `grid_frequency`, `temperature`,
  `pv_input`, `internal`.
- Máximos aceptados: 1500 V en continua, 500 V en alterna, 200 A, 60 kW, 70 Hz, de -40 a
  150 °C, 1500 kWh y 24 h al día.
- `SajClient` y `normalize_host` lanzan `ValueError` si el host no es válido;
  `SajClient`, también si el usuario contiene `:`. El config flow debe tratarlo.
- El manifest ya declara `config_flow: true`. HA importa `config_flow.py` al montar una
  entrada, así que la fase 2 necesita al menos uno mínimo para probar alta y baja.

### Filtro de contadores

- Contadores: total y hoy de energía, total y hoy de horas, CO2.
- Solo se aceptan lecturas con estado `normal`.
- Una bajada, o un salto mayor de 100 kWh / 24 h / 100 kg, necesita 10 lecturas
  seguidas coherentes antes de aceptarse.
- Al cambiar el día (hora local) los contadores de hoy pasan a 0.
- Lo de hoy no puede subir más que el total (con 0,2 de margen por el redondeo). Si sube,
  es que aún es lo de ayer, y necesita las mismas 10 lecturas (fase 5).

### Coordinador

- Cada 30 s despierto, cada 2 min dormido.
- Cada 10 min: señal WiFi, registro de averías y guardado en `Store`. También se
  guarda al dormirse. Se guardan contadores, fecha y última avería.
- Al conectar por primera vez, y al volver tras un silencio, se lee `info.php` y se
  comprueba que el número de serie es el de la entrada. Si es otro inversor:
  `UpdateFailed` y aviso en Reparaciones. Si `info.php` no existe, se continúa.
- Hasta 2 fallos seguidos se toleran con el último dato. Al tercero: si el sol está
  por debajo de **10 grados** de elevación, dormido; si no, no disponible.
- Un solo mensaje `info` al dormirse y otro al despertar.
- Si HA arranca de noche, se monta con los datos del `Store`. Si arranca de día y no
  responde, `ConfigEntryNotReady`.

| Situación | Potencia | Energía | V, A, Hz, °C, señal | Estado |
|---|---|---|---|---|
| Dormido (sin respuesta y sol bajo) | 0 W | se conserva; hoy = 0 tras medianoche | no disponible | `sleeping` |
| Sin respuesta y sol alto | no disponible | no disponible | no disponible | no disponible |
| Despierto y falta un dato suelto | desconocido | se conserva | desconocido | el que dé |

La excepción nocturna se aparta de la letra de `entity-unavailable`: documentarla en
`quality_scale.yaml` y en el README.

#### Concretado en la fase 2

Cambios y precisiones del diseño:

- **Tareas lentas** (señal, averías y guardado): nunca en la primera lectura, porque aún
  no hay entidades que puedan recibir una avería nueva. Van en la siguiente, a los 30 s,
  y luego cada 10 min. Montar la entrada son solo dos peticiones.
- **Averías nuevas**: son las que empiezan más de 60 s después de la última conocida (así
  no cuenta como nueva la mitad de una avería duplicada cortada por la página). "Primera
  lectura" es la primera vez que se lee el registro de ese inversor, y se guarda en el
  almacén. Las que ocurran con Home Assistant apagado sí son nuevas: un corte de luz
  apaga los dos a la vez.
- **Número de serie**: se comprueba tras cualquier fallo de conexión, no solo tras tres.
  Si responde otro inversor, no hay tolerancia: no disponible al momento.
- **401**: tampoco se tolera. Lanza `ConfigEntryAuthFailed` y se deja de preguntar hasta
  que se recargue la entrada.
- **Dormido** exige que no responda. Una respuesta inválida con el sol bajo es "no
  disponible", salvo que ya estuviera dormido: entonces es que está arrancando.
- **De noche y sin almacén** también se monta: energía desconocida, 0 W y `sleeping`.
- **Contadores**: con un estado distinto de `normal`, o si falta el dato, se empieza de
  nuevo a contar las 10 lecturas. Un reloj que retrocede no cambia de día.
- Con el inversor no disponible se pregunta cada 30 s, como despierto.

Lo que debe saber la fase 3:

- `config_flow.py` solo tiene la clase `SajConfigFlow` con `VERSION = 2`, sin pasos.
  Faltan los textos `config` en `translations/`, que ya tienen `exceptions` e `issues`.
- El coordinador espera en `entry.data` el host **ya normalizado** (lo usa tal cual en la
  dirección del dispositivo) y, si hacen falta, usuario y contraseña. `entry.unique_id`
  es la serie exacta que da `parse_info`; el título se usa como nombre del dispositivo.
- HA abre el `reauth` solo si existe `async_step_reauth`. `reauth` y `reconfigure` deben
  recargar la entrada. El aviso `wrong_inverter` dice que se cambie la dirección en la
  integración: necesita `reconfigure`. El aviso se borra solo al responder el correcto.
- El dispositivo se registra con identificador `(DOMAIN, serie)` y, cuando se conoce, la
  MAC, que es lo que necesita `dhcp` con `registered_devices`.
- Comprobado en HA 2026.12.3: `ConfigEntryNotReady` dentro de `async_migrate_entry` deja la
  entrada en `SETUP_RETRY` y la migración se reintenta. `ConfigEntryAuthFailed` ahí **no**
  abre el `reauth`.
- Almacén: `get_store(hass, entry_id)`. Una entrada migrada de noche no tiene, así que
  la energía será desconocida hasta la mañana.
- Pruebas: `mock_inverter`, `mock_config_entry` y `noon` en `conftest.py`; `poll`,
  `poll_at` y `setup_entry` en `common.py`.

Lo que debe saber la fase 4:

- Añadir las plataformas a `PLATFORMS` en `__init__.py`; sin entidades el coordinador no
  pregunta. Los sensores de prueba de `conftest.py` sobran cuando existan los de verdad.
- Las descripciones heredan de `SajEntityDescription`. `available_asleep=True` en los 5
  contadores, las 4 potencias, `running_state`, `last_fault` y `fault`.
- Todos los números, también `wifi_signal`, están en `data.values.get(clave)`. **Dormido,
  `values` lleva las 4 potencias a 0 aunque la entrada solar no exista**: para decidir qué
  entidades crear, mirar `values` solo si `not data.sleeping`.
- `data.new_faults` va de antigua a nueva y solo vale para esa lectura.
- **No disparar averías si `last_update_success` es falso.** Ante un fallo que no se tolera
  (401), HA avisa a las entidades con los datos de la lectura anterior, `new_faults`
  incluido. La entidad de evento debe comprobarlo, con una prueba que lo cubra.
- `coordinator.info` tiene modelo y versiones de firmware, para el diagnóstico.

Por observar con el inversor real en la fase 5: qué da `today_generated` al despertar
(si repitiera el valor de ayer ya en estado `normal`, el filtro lo aceptaría) y a qué
altura del sol se apaga y se enciende.

### Entidades

- ID único `{serie}_{clave}`. **Conservar las claves antiguas** (`total_generated`,
  `today_generated`, `total_running_time`, `today_running_time`,
  `grid_connected_power`, `grid_connected_frequency`, `running_state`,
  `device_temperature`, `bus_voltage`, `co2_emission_reduction`, `pvN_voltage`,
  `pvN_current`, `pvN_strcurrM`, `lineN_voltage`, `lineN_current`).
- Nuevas: `pvN_power`, `wifi_signal` (desactivada por defecto), `last_fault`
  (fecha, con códigos en atributos) y la entidad de evento `fault`.
- Los canales que no existen no crean entidad. Si aparecen más tarde, se añaden; al
  arrancar dormido se crean los que ya estén en el registro.
- `today_generated` pasa a `TOTAL_INCREASING`; las horas usan `DURATION`.
- `running_state` pasa a `ENUM`: `not_connected`, `waiting`, `normal`, `error`,
  `upgrading`, `sleeping`. **Rompe automatizaciones** que comparen con `Normal` u
  `Offline`: avisar en el CHANGELOG.
- Desactivadas por defecto: tensión de bus, corrientes por string, señal WiFi.
- El evento `fault` solo se dispara con averías nuevas; en la primera lectura no.
- La hora de las averías es la del inversor, interpretada en la zona horaria de HA.

### Configuración

- Paso `user`: solo host. Si responde 401, paso `credentials`. Sin respuesta: error
  que recuerde que de noche se apaga. ID único = número de serie.
- `reauth`, `reconfigure` (mismo número de serie obligatorio) y `dhcp` con
  `registered_devices: true` (localiza la entrada por la MAC y actualiza la IP).
- `discovery` exento: la MAC es de Espressif (genérica) y no hay un anuncio propio
  conocido en la red.

### Migración v1 -> v2

- Serie: del registro de dispositivos si ya estaba; si no, leer `info.php`; si no
  responde, `ConfigEntryNotReady` (HA 2026.12 reintenta la migración).
- ID únicos `{entry_id}_{clave}` -> `{serie}_{clave}`, conservando `entity_id` e
  historial. Unificar el dispositivo identificado por `entry_id` con el de la serie.
- Borrar del registro PV3 y strings que sigan desactivados por la integración.
- Quitar `path`, normalizar el host y, si el título era la IP, cambiarlo a `SAJ R5`.

#### Concretado en la fase 3

Cambios y precisiones del diseño, en la configuración:

- El paso `credentials` es el mismo para `user`, `reconfigure` y `reauth`. Propone el
  usuario guardado, nunca la contraseña.
- Antes de guardar se leen `info.php` (la serie) y `status.php`, para no dar de alta un
  inversor cuyos datos no se entienden.
- Añadir un inversor que ya está configurado, pero en otra dirección, actualiza la
  dirección de la entrada que ya existe y avisa de que ya estaba.
- `dhcp` guarda la IP en lugar de lo que hubiera, aunque fuera un nombre de red.
- Una entrada antigua que no se ha podido migrar también se puede reconfigurar. Es la
  salida si cambió la IP o si ahora pide contraseña.

En la migración:

- **Los registros se migran en cada arranque**, no solo en `async_migrate_entry`. HA guarda
  la entrada al cabo de 1 s, pero los registros de entidades y dispositivos hasta 3 min
  después: un corte de luz entre medias dejaría la entrada ya migrada y las entidades con
  el ID antiguo, sin dueño. Si no hay nada que migrar, no hace nada.
- La serie del registro de dispositivos solo vale si hay **una** con formato válido. La
  versión 1 no comprobaba lo que leía; si hay varias o ninguna, se lee `info.php`.
- Se unifican **todos** los dispositivos antiguos de la entrada, no solo el identificado
  por `entry_id`. Área, etiquetas y nombre puesto por el usuario pasan al que queda; si
  los dos tienen, gana el de la serie.
- Un canal opcional se borra solo si lo desactivó la integración y conserva todo lo
  original: `entity_id`, nombre, icono, área, etiquetas, alias, categorías y opciones.
  Antes de borrarlo se le pone el ID nuevo, y así recupera su `entity_id` si reaparece.
- Un 401 durante la migración es "se reintentará", no `ConfigEntryAuthFailed`: ese error
  la detiene del todo y HA no pide la contraseña.
- Dos entradas antiguas del mismo inversor: se migra la primera. La segunda queda intacta,
  con un error que dice qué entrada lo tiene ya, para que el usuario la borre.

Lo que debe saber la fase 4:

- Quien actualiza **conserva sus `entity_id` antiguos**, como `sensor.192_0_2_10_energy`.
  Los nuevos se llamarán `sensor.saj_r5_*`. Las pruebas no deben suponer uno u otro:
  buscar por ID único `{serie}_{clave}`.
- El arranque dormido "crea los que ya estén en el registro": ahí puede haber PV2 aunque
  no exista, porque la versión 1 lo creaba siempre, y canales opcionales que el usuario
  haya tocado.
- Las claves de las entidades no pueden cambiar: la migración ya las ha guardado así.
- En `translations/` faltan los textos `entity`. Ya están `config`, `exceptions` e
  `issues`, en los dos idiomas.
- `OldVersion`, en `tests/test_migration.py`, reproduce lo que deja la versión 1 en los
  registros. Sirve para probar que los sensores definitivos recogen los antiguos.

Queda para la fase 5: probar la actualización sobre una copia de la instalación real.
hassfest ya pasa sin errores con `dhcp` y los textos nuevos (revisión de la fase 3).

#### Concretado en la fase 4

Cambios y precisiones del diseño:

- **Logotipo**: el de SAJ, por decisión del propietario. Son los archivos sin retocar que
  usa Home Assistant para su integración oficial `saj`
  (`https://brands.home-assistant.io/brands/saj/`). Llevan el fondo blanco incluido. No hay
  variantes `dark_`: allí son idénticas a las normales y HA usa estas si faltan.
- **El registro de averías espera a que Home Assistant haya arrancado** (cambio en
  `coordinator.py`). Las automatizaciones son lo último que arranca, y una avería leída
  antes se perdería. Con él esperan también la señal WiFi y el guardado.
- **Orden al avisar de averías**: primero la entidad vuelve a estar disponible y después
  se dispara, con una escritura por avería. HA ignora un evento que llega justo desde "no
  disponible", y con una sola escritura las automatizaciones solo verían la última.
- **Canales** son las entradas solares, sus strings y las fases. El resto de sensores se
  crea siempre, aunque el inversor no dé el dato. El registro solo se consulta al arrancar
  dormido; despierto manda la lectura.
- `last_fault` y `fault` llevan `codes` y `descriptions` (los textos oficiales de SAJ, en
  inglés). `last_fault` añade `category`; `fault`, `time`, con su diferencia horaria.
- Hora de las averías: se usa la diferencia horaria del día de la avería. La hora que se
  repite en octubre se toma como la primera; la que no existe en marzo, como si no se
  hubiera cambiado el reloj.
- Categoría "diagnóstico": temperatura, tensión de bus, horas, señal WiFi y averías. Las
  tensiones, corrientes y la frecuencia no la llevan, como en otras integraciones.
- Los nombres repetidos usan huecos (`Solar input {input} power`), así que
  `translation_key` no siempre es igual a la clave.
- El diagnóstico no incluye título, dirección, ID únicos ni dispositivo. De los errores
  solo da el tipo, el motivo y el mensaje del cliente, que nunca lleva datos privados.

Lo que debe saber la fase 5:

- Quien venga de la versión 1 con un inversor sin PV2 verá esos sensores como "ya no
  proporcionados": HA deja borrarlos a mano. No se borran solos, para no perder historial.
- Si se actualiza de noche, los sensores nuevos `pvN_power` aparecen por la mañana.
- Si HA se reinicia o se recarga la entrada con la entidad `fault` "no disponible", HA no
  recupera su último evento y queda "desconocido". Es así en todas las entidades de evento
  y no dispara nada.
- En `quality_scale.yaml`: `dynamic-devices` y `stale-devices` no aplican (un solo
  dispositivo), y la excepción nocturna va en `entity-unavailable`.
- Ayudas de `tests/common.py`: `get_state` (por ID único), `fault_log` y `MISSING`. Las
  pruebas de averías están en `test_event.py`, con una automatización de verdad.
- En las pruebas de diagnóstico el reloj se fija antes que `hass_client`: si no, HA rechaza
  el permiso de acceso.

Para la fase 6: decir en el README que la integración no es oficial y que el nombre y el
logotipo son de SAJ; y avisar en el CHANGELOG de los estados nuevos de `running_state`.

#### Concretado en la fase 5

Qué se arregló en la revisión, cada cosa con una prueba que fallaba antes:

- **La energía de ayer ya no se cuenta como de hoy** (`counters.py`). Era el riesgo que dejó
  apuntado la fase 2. Simulando un inversor que la repite al despertar, `today_generated`
  sumaba un día entero de más. Ahora se compara con lo que ha subido el total.
- **Un número absurdamente largo** en una respuesta provocaba un error no controlado. Ahora
  ese dato se descarta, como cualquier otro imposible (`models.py`).
- **Las pruebas dejaban archivos** en `tests/testing_config`. Ahora Home Assistant escribe
  en una carpeta temporal.
- Cinco pruebas más donde un cambio a propósito en el código no lo notaba nadie: el nombre
  del dispositivo en un primer arranque de noche, que el aviso de Reparaciones no se ofrece
  como arreglable, los ayudantes desactivados del usuario al unir dos dispositivos, que el
  día empieza una sola vez, y que no se confunden los firmware maestro y esclavo.
- Otra que cruza las cuatro páginas del inversor entre sí, por lo visto con el real (abajo).

Cómo se revisó, además de leerlo entero: respuestas y direcciones al azar, cambios a propósito
en el código para ver si alguna prueba lo nota, y seis simulaciones de cuatro días con cortes,
basura, ceros, energía de ayer y reinicios. La energía contada y la real no se separan más de
0,02 kWh. Los datos reales del inversor (IP, serie, MAC y WiFi) se buscaron en todos los
archivos del proyecto y no aparece ninguno.

`quality_scale.yaml`:

- 54 reglas: 31 cumplidas, 12 que no aplican y 11 pendientes, **todas de documentación**.
- `hassfest` **no lee ese archivo** en una integración personalizada: termina antes de
  mirarlo. Se comprobó aparte, con el esquema y los validadores de `script/hassfest`.
  El único que protesta es `strict-typing`, porque la lista `.strict-typing` es solo del
  núcleo; aquí equivale a `mypy --strict`.
- El manifest **no declara `quality_scale`**. Home Assistant lo ignora en las integraciones
  personalizadas (siempre muestra "custom") y hoy no se cumpliría ni el bronce, por la
  documentación. Si la fase 6 la completa, se puede decir en el README que sigue las reglas
  del nivel platino, sin ser oficial.
- `async-dependency` y `dependency-transparency` no aplican porque no hay librería externa.

Con el inversor real, solo leyendo y con el código final:

- Alta desde el asistente, lecturas cada 30 s y tareas lentas cada 10 min, sin ningún fallo
  de lectura en `status/status.php`. Respuestas de 0,2-0,3 s, y a veces de 1 a 3,3 s.
- El despertar, sacado del historial que guardó la versión 1 esa misma mañana: **no repite la
  energía de ayer**. Da una lectura con `not_connected` y todo a cero, también los totales;
  luego `waiting` con los totales buenos y lo de hoy a cero; y `normal` unos 50 min después.
  El filtro no hace caso de los dos primeros estados, así que ese cero no llega a HA.
- Una vez contestó a `wifi.php` con los 35 campos de `status/status.php`. Se descartó, y la
  señal WiFi se vuelve a pedir a los 10 min.
- El anochecer: `normal`, luego `waiting` con 0 W y, cuando deja de contestar, `sleeping` al
  tercer fallo. Las energías se conservan. El inversor volvió una vez en `waiting` antes de
  dormirse del todo, y la integración lo siguió sin problemas.
- Arranque con el inversor ya dormido: carga en unos 7 s con las energías, 0 W y la última
  avería. Un reinicio de Home Assistant de noche no pierde nada.
- El umbral de 10 grados se queda: se durmió con el sol por debajo del horizonte. El detalle
  está en `REFERENCIA_INVERSOR.md`, "Horario observado".

- El primer despertar con la versión nueva, visto el 2026-12-27 en el historial de Home
  Assistant del usuario: a medianoche lo de hoy pasa a 0 con el inversor dormido, y al
  despertar no vuelve la energía de ayer ni aparece ningún total a 0. Lo de hoy y el total
  subieron lo mismo (0,22 kWh), y las estadísticas por horas, sin ningún salto.

En la instalación real del usuario (actualizada por él desde el Marketplace, y comprobada solo
leyendo):

- La entrada carga, con un solo dispositivo y 25 entidades, todas con el ID nuevo. Las que ya
  existían conservan su `entity_id`, de día todas tienen valor y no hay avisos ni errores.
- Los valores coinciden con los del observador, y las estadísticas siguen sin salto.
- **Se confirma el fallo de la versión 1**: aquel cero de cada mañana sumaba de golpe toda la
  energía de la vida del inversor. Pasó 131 de 195 días y dejó unos 2,7 millones de kWh falsos
  en las estadísticas de la energía total. La versión nueva no lo repite, pero **lo ya
  guardado no se corrige solo**. Contarlo en el CHANGELOG, con cómo arreglarlo a mano.
- Con permiso del usuario se corrigieron la energía total, el CO2 y el tiempo en marcha
  total: 140 ajustes en cada uno con `recorder/adjust_sum_statistics`, y ahora lo sumado
  coincide con el contador. En `today_generated` la versión 1 dejó días negativos, porque
  restaba al volver a cero; eso no se ha tocado.

Publicado el 2026-12-26 por petición directa del usuario, para probarlo desde Home Assistant:
repositorio público `mactron254/home-assistant-saj-r5-web`, rama `main`, sin versiones
(*releases*), sin README y sin flujos. Los commits usan el correo anónimo de GitHub.

Lo que debe saber la fase 6:

- **Sensor nuevo, pedido por el usuario el 2026-12-27: potencia solar total.** Clave
  `total_pv_power`, nombres `Potencia solar total` y `Total solar power`. Es la suma de las
  `pvN_power` de las entradas que existen, en W, `MEASUREMENT`, activado por defecto y sin
  categoría. No es lo mismo que `grid_connected_power`, que es lo que sale del inversor hacia
  la red, ya con sus pérdidas: con la muestra de `status.csv` son unos 1017 W y 993 W.
  - Se calcula en `parse_status`, junto a las `pvN_power`. Una entrada sin tensión ni
    corriente no existe y no cuenta. Si a una que existe le falta uno de los dos datos, esa
    lectura no da total, para no enseñar una suma a medias. Sin ninguna entrada, tampoco.
  - Dormido vale 0: añadir la clave a `_POWERS` y `available_asleep=True`.
  - Va en `SENSORS`, no en los canales: se crea siempre, también al arrancar de noche.
- El repositorio ya existe y es público: falta el README, el CHANGELOG, los flujos, los temas
  (*topics*) y la primera versión. El Marketplace instala ahora desde `main`.
- Reglas de documentación pendientes: `docs-high-level-description`,
  `docs-installation-instructions`, `docs-removal-instructions`,
  `docs-installation-parameters`, `docs-data-update`, `docs-examples`,
  `docs-known-limitations`, `docs-supported-devices`, `docs-supported-functions`,
  `docs-troubleshooting` y `docs-use-cases`. Al terminarlas, pasarlas a `done`.
- Limitaciones que contar en el README: la excepción nocturna; que depende de la ubicación
  y la zona horaria puestas en Home Assistant; que donde el sol no sube de 10 grados en
  invierno un corte de día parecerá sueño; que una mañana muy oscura puede salir "no
  disponible" hasta que el inversor encienda; y que la hora de las averías es la del inversor.

#### Concretado en la fase 6

- **Potencia solar total** (`total_pv_power`): como estaba diseñada. Con el inversor real, 472,6 W
  de las placas y 462 W entregados. Aparece también en instalaciones que ya existían, de día y
  de noche.
- El propietario decidió dejar el nombre `Potencia actual` (2026-12-27). El README explica en qué
  se diferencia de la nueva.
- **Documentación**: `README.md` y `CHANGELOG.md` en inglés, `README.es.md` y `CHANGELOG.es.md` en
  español. Las 11 reglas pendientes están en `done`: 42 cumplidas y 12 que no aplican.
- **`tests/test_docs.py` comprueba la documentación contra el código**, en los dos idiomas:
  nombres de entidades, estados, tipos de avería, campos y errores del formulario, enlaces y
  versiones. También ejecuta las cuatro automatizaciones de ejemplo. Si se cambia un nombre en
  `translations/`, hay que cambiarlo en los README.
- Los nombres de los menús de Home Assistant salen de sus propios textos (interfaz
  `20261125.7`), no de memoria. HACS viene ahora dentro de Home Assistant como "Marketplace".
- **Flujos**: `checks.yaml` (`ruff`, `mypy`, `pytest` con 100 % de cobertura) y `validate.yaml`
  (`hassfest` y HACS, también cada lunes). Las acciones van fijadas por su commit, menos la de
  HACS: su última versión es de 2022 y su documentación pide la rama `main`.
- **Dependabot** solo vigila las acciones. Las versiones de `requirements-dev.txt` van con la de
  Home Assistant y se cambian a mano, junto con `hacs.json`, los README y los CHANGELOG.

Para publicar otra versión:

1. Cambiar `version` en `manifest.json` y añadir el apartado en los dos CHANGELOG, con la misma
   versión y la misma fecha. `test_versions` avisa si no coinciden.
2. Subir a `main` y esperar a que los flujos estén en verde.
3. Crear la versión en GitHub con una etiqueta igual a `version`, sin `v` delante. El
   Marketplace la ofrece a todo el que tenga la integración instalada.

## Fases

| Fase | Contenido | Estado |
|---|---|---|
| 0 | Análisis, diseño, grafo y muestras | hecha |
| 1 | Base del proyecto, `models.py`, `faults.py`, `api.py` y sus pruebas | hecha (2026-12-26) |
| 2 | `counters.py`, `coordinator.py`, `entity.py`, `__init__.py` (alta y baja) y pruebas | hecha (2026-12-26) |
| 3 | `config_flow.py`, migración v1 -> v2, traducciones y pruebas | hecha (2026-12-26) |
| 4 | `sensor.py`, `event.py`, `diagnostics.py`, iconos, logo y pruebas | hecha (2026-12-26) |
| 5 | Cobertura > 95 %, `mypy --strict`, `ruff`, hassfest, prueba con el inversor real y revisión | hecha (2026-12-26) |
| 6 | README (es/en), CHANGELOG, flujos de GitHub y publicación con permiso | hecha (2026-12-27) |

### Condiciones para cerrar cualquier fase

- `ruff check`, `ruff format --check`, `mypy --strict` y `pytest` sin errores, con la
  salida real a la vista.
- `hassfest` sin integraciones inválidas.
- `graphify update .` para refrescar el grafo.
- Tabla de fases actualizada.
