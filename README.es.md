# SAJ Local Web

[English](README.md) · **Español**

Una integración de [Home Assistant](https://www.home-assistant.io) para los inversores solares R5 de [SAJ](https://www.saj-electric.com). Muestra lo que producen tus placas, la energía de cada día, el estado del inversor y sus averías. Lee la página web que el inversor tiene en tu propia red, así que no necesita la nube, ni una cuenta de SAJ, ni Modbus.

> [!IMPORTANT]
> Esta integración no es oficial. No la hacen, ni la mantienen, ni la revisan SAJ ni Home Assistant. El nombre y el logotipo de SAJ son de SAJ. Home Assistant tiene [otra integración para inversores SAJ](https://www.home-assistant.io/integrations/saj), que no es esta.

- [Para qué sirve](#para-qué-sirve)
- [Dispositivos compatibles](#dispositivos-compatibles)
- [Instalación](#instalación)
- [Configuración](#configuración)
- [Qué ofrece](#qué-ofrece)
- [Qué pasa de noche](#qué-pasa-de-noche)
- [Cómo se actualizan los datos](#cómo-se-actualizan-los-datos)
- [Ejemplos](#ejemplos)
- [Limitaciones](#limitaciones)
- [Solución de problemas](#solución-de-problemas)
- [Actualizar](#actualizar)
- [Desinstalar](#desinstalar)

## Para qué sirve

- Ver cuánta potencia solar tienes ahora mismo, en total y en cada entrada solar.
- Añadir tu producción solar al panel de Energía de Home Assistant y guardar su historial.
- Encender el termo, la lavadora o el cargador del coche cuando hay sol de sobra.
- Recibir un aviso cuando el inversor apunta una avería, como un corte de luz o una tensión de la red demasiado alta.
- Darte cuenta de que un grupo de placas produce menos que el otro, por una sombra, por suciedad o por un cable roto.

## Dispositivos compatibles

| Inversor | ¿Funciona? |
|---|---|
| SAJ R5 trifásico, con su módulo WiFi integrado | Sí. Es con el que se ha hecho y probado. |
| Otros SAJ R5, también monofásicos | Deberían, si tienen la misma página web local. Sin probar. |
| Sununo Plus, Suntrio Plus y Sunfree | Quizá. La integración conoce los nombres de esos modelos, pero no se ha probado con ellos. |

Para saber si el tuyo puede funcionar, abre `http://` seguido de la dirección del inversor, como `http://192.0.2.10`, en un navegador de tu red. Si ves una página con los datos del inversor en directo, es posible que funcione.

### Dispositivos no compatibles

- Inversores sin esa página web local, que solo mandan sus datos a la nube de SAJ.
- Inversores híbridos y baterías. La integración solo entiende de producción solar.
- Medidores. El inversor no sabe lo que gasta tu casa, ni lo que compras o vendes a la red.

Si la pruebas con otro modelo, por favor, [cuenta cómo te ha ido](https://github.com/mactron254/home-assistant-saj-r5-web/issues).

## Instalación

### Antes de empezar

1. Necesitas Home Assistant 2026.12.3 o posterior.
2. El inversor tiene que estar conectado a tu WiFi, en la misma red que Home Assistant.
3. Busca en el router la dirección IP del inversor y ponla como fija.
4. Hazlo de día. El inversor se apaga cuando no hay sol, y entonces no responde nadie.
5. Comprueba que la ubicación y la zona horaria de Home Assistant son correctas. Se usan para saber si es de noche.

### Paso 1: instalarla desde el Marketplace

El Marketplace, que antes se llamaba HACS, viene con Home Assistant.

[![Abrir este repositorio en el Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mactron254&repository=home-assistant-saj-r5-web&category=integration)

1. Pulsa el botón de arriba. Si no funciona, abre **Configuración** > **Marketplace**, elige **Añadir desde enlace**, pega `https://github.com/mactron254/home-assistant-saj-r5-web` y elige el tipo **Integración**.
2. Si aún no has conectado el Marketplace con una cuenta de GitHub, te lo pedirá. Hace falta para añadir repositorios que no están en su catálogo.
3. Elige **Instalar**.
4. Reinicia Home Assistant.

<details>
<summary>Instalarla a mano, sin el Marketplace</summary>

1. Descarga el código de la [última versión](https://github.com/mactron254/home-assistant-saj-r5-web/releases/latest).
2. Copia la carpeta `custom_components/saj_local_web` en la carpeta `custom_components` de la configuración de tu Home Assistant. Si no existe, créala.
3. Reinicia Home Assistant.

</details>

### Paso 2: añadir tu inversor

[![Añadir la integración a Home Assistant.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=saj_local_web)

1. Pulsa el botón de arriba, o ve a **Configuración** > **Dispositivos y servicios** > **Añadir integración** y busca **SAJ Local Web**.
2. Escribe la dirección del inversor.
3. Si el inversor pide un usuario y una contraseña, escríbelos también.

Si tienes varios inversores, añade la integración una vez para cada uno.

## Configuración

Estos son los campos que puede que tengas que rellenar:

| Campo | Qué es |
|---|---|
| **Dirección** | La dirección IP del inversor, como `192.0.2.10`, o su nombre en la red. La puedes ver en el router. Si la página web usa otro puerto, añádelo al final: `192.0.2.10:8080`. |
| **Usuario** | El que usas para entrar en la página web del inversor. Solo se pide si el inversor lo exige. |
| **Contraseña** | La contraseña de ese usuario. |

No hay más opciones. Si cambia la dirección, abre la integración en **Configuración** > **Dispositivos y servicios** y elige **Reconfigurar** en el menú de tu inversor. Home Assistant también puede notar el cambio él solo y actualizar la dirección.

## Qué ofrece

Un dispositivo con estas entidades. Las de las entradas solares y las fases solo se crean si tu inversor las tiene: hasta tres entradas, con hasta cuatro cadenas de placas cada una, y hasta tres fases.

### Sensores

| Sensor | Unidad | Qué muestra |
|---|---|---|
| **Potencia actual** | W | Lo que el inversor está entregando ahora, ya convertido para tu casa y la red. |
| **Potencia solar total** | W | Lo que dan ahora todas las placas, antes de que el inversor lo convierta. |
| **Potencia de la entrada solar 1** | W | Lo que dan las placas de una entrada. Una para cada entrada. |
| **Tensión de la entrada solar 1**, **Corriente de la entrada solar 1** | V, A | Una de cada para cada entrada. |
| **Corriente de la entrada solar 1, cadena 1** | A | Una para cada cadena, si el inversor las mide. Desactivada al principio. |
| **Energía de hoy** | kWh | Lo producido desde medianoche. |
| **Energía total** | kWh | Lo producido en toda la vida del inversor. |
| **CO2 evitado** | kg | Lo que calcula el inversor para toda su vida. |
| **Estado** | | Qué está haciendo el inversor. Mira [Estado](#estado). |
| **Tensión de la fase 1**, **Corriente de la fase 1** | V, A | Una de cada para cada fase. |
| **Frecuencia de la red** | Hz | La frecuencia de la electricidad de la red. |
| **Temperatura interna** | °C | Diagnóstico. La de dentro del inversor. |
| **Tiempo en marcha hoy**, **Tiempo en marcha total** | h | Diagnóstico. Cuánto tiempo ha estado funcionando. |
| **Última avería** | | Diagnóstico. Cuándo fue la última avería, con sus detalles como atributos. |
| **Tensión interna en continua** | V | Diagnóstico. Desactivada al principio. |
| **Señal WiFi** | dBm | Diagnóstico. Desactivada al principio. |

Para usar una que está desactivada, ábrela desde la página del dispositivo y actívala.

#### ¿Potencia actual o potencia solar total?

Se parecen, pero miden dos sitios distintos:

- **Potencia solar total** es lo que **entra** en el inversor: la suma de la potencia de todas sus entradas solares.
- **Potencia actual** es lo que **sale** del inversor, y lo que tu casa puede usar de verdad.

La primera suele ser un poco más alta, porque el inversor pierde algo de energía al convertirla. Por ejemplo, con 1018 W de las placas puede entregar 993 W. Usa **Potencia actual** para decidir qué puedes encender, y **Potencia solar total** para vigilar las placas.

El inversor no da la potencia de las placas, solo su tensión y su corriente. La integración las multiplica, así que con muy poco sol los dos sensores pueden no cuadrar bien. Si una de las entradas no da uno de sus dos valores, el total queda desconocido hasta la siguiente lectura, en lugar de enseñar una suma a medias.

#### Estado

| Valor | Lo que ves | Qué significa |
|---|---|---|
| `normal` | Funcionando | Está produciendo. |
| `waiting` | Esperando para arrancar | Está encendido, pero todavía no hay bastante sol, o ya no lo hay. |
| `sleeping` | Dormido, sin sol | Está apagado porque no hay sol. El inversor no puede decirlo: mira [Qué pasa de noche](#qué-pasa-de-noche). |
| `not_connected` | Sin conexión | Lo dice un momento al encenderse. |
| `error` | Avería | Dice que tiene una avería. |
| `upgrading` | Actualizándose | Está actualizando su propio programa. |

En las automatizaciones usa el valor de la primera columna, en minúsculas.

### Eventos

La entidad **Avería**, de diagnóstico, manda un evento por cada avería nueva en el registro del inversor. Las que ya estaban cuando añades el inversor no cuentan como nuevas. Estos son los tipos:

| Tipo | Lo que ves |
|---|---|
| `insulation` | Aislamiento o toma de tierra de las placas |
| `residual_current` | Fuga de corriente |
| `grid_outage` | Corte de luz |
| `grid_voltage` | Tensión de la red fuera de lo normal |
| `grid_frequency` | Frecuencia de la red fuera de lo normal |
| `temperature` | Inversor demasiado caliente o demasiado frío |
| `pv_input` | Problema en una entrada solar |
| `internal` | Avería interna del inversor |

Cada evento lleva estos atributos: `time`, cuándo pasó; `codes`, los números que SAJ da a las averías; y `descriptions`, sus textos oficiales, en inglés. El sensor **Última avería** tiene `category`, con uno de los tipos de arriba, `codes` y `descriptions`.

## Qué pasa de noche

El inversor funciona con energía solar. Cada noche se apaga y desaparece de la red, y eso no es un fallo. Por eso, si no responde y el sol está bajo (a menos de 10 grados sobre el horizonte), la integración entiende que está dormido:

| | Mientras duerme | Si no responde de día |
|---|---|---|
| Potencia | 0 W | No disponible |
| Energía, CO2 y tiempo en marcha | Conservan su valor. Los de hoy pasan a 0 a medianoche. | No disponible |
| Estado | `sleeping` | No disponible |
| Última avería y evento de avería | Se siguen viendo | No disponible |
| Tensiones, corrientes, frecuencia, temperatura y señal WiFi | No disponible | No disponible |

Puedes reiniciar Home Assistant de noche: la energía está guardada y no se pierde.

Al amanecer y al anochecer el estado puede pasar de `waiting` a `sleeping` y volver unas cuantas veces. Es lo que hace el inversor cuando casi no hay sol.

## Cómo se actualizan los datos

La integración pregunta los datos al inversor (sondeo local):

| Qué | Cada cuánto |
|---|---|
| Potencia, energía, estado, tensiones y lo demás | Cada 30 segundos |
| Señal WiFi y registro de averías | Cada 10 minutos |
| Mientras el inversor duerme | Cada 2 minutos, para saber cuándo se despierta |

No se puede cambiar. El servidor web del inversor es muy pequeño, así que la integración nunca le hace dos preguntas a la vez. Solo lee: nunca cambia nada en el inversor.

Una o dos lecturas fallidas seguidas no importan: se queda el último dato. A la tercera, después de un minuto o dos, los sensores pasan a no disponibles, o se entiende que el inversor duerme si el sol está bajo.

Los contadores de energía, CO2 y tiempo están protegidos. Al despertarse, el inversor dice por un momento que nunca ha producido nada, y eso estropearía tus estadísticas. Si un contador baja, o sube demasiado de golpe, no se le hace caso hasta que se lee diez veces seguidas.

## Ejemplos

Estos ejemplos usan los nombres que Home Assistant da a las entidades cuando está en español. Los tuyos pueden ser distintos: los puedes ver en la página del dispositivo. Los avisos salen en el propio Home Assistant. Para recibirlos en el móvil, cambia `persistent_notification.create` por la acción de tu móvil.

<details>
<summary>Panel de Energía</summary>

Ve a **Configuración** > **Energía**, elige **Añadir producción solar** y escoge:

- En **Producción de energía solar**: **Energía total**.
- En **Energía de producción solar**, que es opcional y pide la potencia: **Potencia actual**.

</details>

<details>
<summary>Recibir un aviso cuando hay una avería</summary>

- **Disparador**: el inversor apunta una avería nueva.
- **Acción**: enseñar cuándo pasó y qué fue.

```yaml
alias: Aviso de avería del inversor
mode: queued
triggers:
  - trigger: event.received
    target:
      entity_id: event.saj_r5_averia
    options:
      event_type:
        - insulation
        - residual_current
        - grid_outage
        - grid_voltage
        - grid_frequency
        - temperature
        - pv_input
        - internal
actions:
  - action: persistent_notification.create
    data:
      title: Avería en el inversor solar
      message: >-
        {{ (trigger.to_state.attributes.time | as_datetime).strftime('%H:%M') }}:
        {{ trigger.to_state.attributes.descriptions | join(', ') }}
```

</details>

<details>
<summary>Encender el termo cuando hay sol de sobra</summary>

- **Disparador**: el inversor entrega más de 2000 W durante 10 minutos, o menos de 500 W durante 10 minutos.
- **Acción**: encender o apagar el termo.

De noche la potencia es 0 W, así que el termo no se queda encendido. El inversor no sabe lo que gasta el resto de tu casa: si tienes un medidor, es mejor usar lo que viertes a la red.

```yaml
alias: Calentar el agua con el sol
triggers:
  - trigger: numeric_state
    entity_id: sensor.saj_r5_potencia_actual
    above: 2000
    for: "00:10:00"
    id: "on"
  - trigger: numeric_state
    entity_id: sensor.saj_r5_potencia_actual
    below: 500
    for: "00:10:00"
    id: "off"
actions:
  - action: "switch.turn_{{ trigger.id }}"
    target:
      entity_id: switch.termo
```

</details>

<details>
<summary>Saber cada tarde lo que se ha producido</summary>

- **Disparador**: una hora después de ponerse el sol.
- **Acción**: enseñar la energía del día.

```yaml
alias: Energía solar del día
triggers:
  - trigger: sun
    event: sunset
    offset: "01:00:00"
actions:
  - action: persistent_notification.create
    data:
      title: Energía solar
      message: "Hoy: {{ states('sensor.saj_r5_energia_de_hoy') }} kWh"
```

</details>

<details>
<summary>Recibir un aviso si el inversor deja de responder de día</summary>

- **Disparador**: el estado lleva una hora no disponible. De noche es `sleeping`, así que no avisa.
- **Acción**: decirte que le eches un vistazo.

```yaml
alias: El inversor no responde
triggers:
  - trigger: state
    entity_id: sensor.saj_r5_estado
    to: unavailable
    for: "01:00:00"
actions:
  - action: persistent_notification.create
    data:
      title: Inversor solar
      message: Lleva una hora sin responder y no es de noche.
```

</details>

## Limitaciones

- Solo puede leer. No puedes encender ni apagar el inversor, ni cambiar sus ajustes.
- No sabe lo que gasta tu casa, ni lo que compras o vendes a la red.
- Para saber si es de noche usa la ubicación y la zona horaria de Home Assistant. Si están mal, los sensores fallarán al amanecer y al anochecer.
- Si hay un fallo mientras el sol está bajo, parecerá que el inversor duerme. Donde el sol no sube de 10 grados en invierno, eso es todo el día.
- En una mañana muy oscura, o con sombra en las placas, los sensores pueden estar un rato no disponibles, hasta que el inversor tenga luz para encenderse.
- La hora de las averías es la del reloj del inversor. Si ese reloj está mal, la hora también.
- Solo se leen las 10 últimas líneas del registro de averías, cada 10 minutos, y el inversor suele escribir la misma avería dos veces. Si hay muchas averías en pocos minutos, puede perderse alguna.
- Las descripciones de las averías están solo en inglés, tal como las escribió SAJ.
- Home Assistant no puede encontrar un inversor nuevo él solo, porque nada de lo que manda a la red dice lo que es.
- La página web del inversor no va cifrada, así que alguien en tu red podría ver sus datos, y también su contraseña si la tiene.

## Solución de problemas

<details>
<summary>"Nadie responde en esa dirección" al añadir el inversor</summary>

1. Si está oscuro, espera a que sea de día. El inversor está apagado.
2. Abre la dirección del inversor en un navegador. Si ahí tampoco se abre, busca en el router su dirección actual.
3. Comprueba que el inversor está conectado a tu WiFi, y que Home Assistant está en la misma red.

</details>

<details>
<summary>"En esa dirección responde algo, pero no como un inversor SAJ R5"</summary>

1. Comprueba que la dirección es la del inversor, y no la de otro aparato.
2. Si el inversor se acaba de encender, espera unos minutos y prueba otra vez.
3. Si es otro modelo, puede que no sea compatible. Mira [Dispositivos compatibles](#dispositivos-compatibles).

</details>

<details>
<summary>Todos los sensores están no disponibles de día</summary>

1. Abre la página web del inversor en un navegador. Si no se abre, el problema está en la WiFi o en el inversor.
2. Si su dirección ha cambiado, elige **Reconfigurar** en el menú de tu inversor y escribe la nueva. Después, ponla como fija en el router.
3. Si es temprano y está muy nublado, espera. El inversor necesita algo de luz para encenderse.

</details>

<details>
<summary>"Responde otro inversor en lugar de…" en las reparaciones de Home Assistant</summary>

El router ha dado la dirección a otro inversor. Para que no se mezclen sus datos, no se usan. Busca en el router la dirección actual del tuyo y cámbiala con **Reconfigurar**. El aviso desaparece solo cuando responde el inversor correcto.

</details>

<details>
<summary>Home Assistant vuelve a pedir el usuario y la contraseña</summary>

El inversor rechaza los que están guardados, probablemente porque alguien los ha cambiado. Escribe los nuevos en el aviso de **Configuración** > **Dispositivos y servicios**.

</details>

<details>
<summary>La energía es desconocida</summary>

Pasa si el primer arranque es de noche: el inversor está apagado y todavía no hay nada guardado. La energía aparece por la mañana, cuando el inversor empieza a producir. Los sensores de las entradas solares y de las fases también aparecen por la mañana.

</details>

<details>
<summary>El panel de Energía muestra una cantidad de energía imposible</summary>

Si usaste la primera versión de la integración, lo dejó ella. Mira cómo arreglarlo en la [lista de cambios](CHANGELOG.es.md).

</details>

<details>
<summary>Pedir ayuda</summary>

1. Ve a **Configuración** > **Dispositivos y servicios** > **SAJ Local Web**.
2. En el menú de tu inversor, elige **Descargar diagnósticos**. Ese archivo no lleva el número de serie, ni la dirección, ni la contraseña, ni el nombre de tu WiFi.
3. Si te piden un registro, elige **Habilitar el registro de depuración** en el menú de la integración, espera a que vuelva a pasar el problema y elige **Deshabilitar el registro de depuración**: se descarga el registro. Lleva la dirección de tu inversor en tu red, así que bórrala del archivo si no quieres compartirla.
4. [Abre un aviso](https://github.com/mactron254/home-assistant-saj-r5-web/issues), explica qué pasa y adjunta el archivo.

</details>

## Actualizar

El Marketplace te avisa cuando hay una versión nueva. Antes de actualizar, haz una copia de seguridad y lee la [lista de cambios](CHANGELOG.es.md). Después, reinicia Home Assistant.

## Desinstalar

1. Ve a **Configuración** > **Dispositivos y servicios** > **SAJ Local Web**, abre el menú de tu inversor y elige **Eliminar**. Se borran su dispositivo, sus entidades y lo que la integración había guardado.
2. Home Assistant te pregunta si también quieres desinstalarla del Marketplace. Elige **Desinstalar**. Si la instalaste a mano, borra la carpeta `custom_components/saj_local_web`.
3. Reinicia Home Assistant.

En el inversor no hay nada que deshacer, porque la integración nunca lo cambia. El historial de la energía se queda en Home Assistant. Si no lo quieres, bórralo en **Configuración** > **Herramientas** > **Estadísticas**.

## Calidad

La integración sigue las reglas del nivel platino de la [escala de calidad de Home Assistant](https://www.home-assistant.io/docs/quality_scale/). Es una valoración propia: Home Assistant solo puntúa sus propias integraciones. Las reglas, una por una, están en [quality_scale.yaml](custom_components/saj_local_web/quality_scale.yaml).

Para trabajar en el código necesitas Python 3.14:

```bash
python3.14 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
ruff check && ruff format --check && mypy && pytest --cov
```

Las notas sobre el protocolo del inversor y el diseño están en [docs](docs).

## Licencia

El código tiene la [licencia MIT](LICENSE). El nombre y el logotipo de SAJ son de SAJ, y aquí solo se usan para decir para qué aparato es esto.
