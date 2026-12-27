# Cambios

[English](CHANGELOG.md) · **Español**

## 1.0.0 - 2026-12-27

Primera versión publicada. Está hecha de nuevo desde cero a partir de otra anterior, la 0.1.0, que nunca se publicó aquí. Si no has usado aquella, no tienes que hacer nada especial: sigue los [pasos de instalación](README.es.md#instalación).

### Si vienes de la versión 0.1.0

**Haz una copia de seguridad antes de actualizar** (**Configuración** > **Sistema** > **Copias de seguridad**). La actualización cambia cómo se guarda el inversor en Home Assistant, así que la versión antigua ya no puede arrancar con él. La única forma de volver atrás es restaurar la copia.

Tus sensores conservan su `entity_id`, su historial y los nombres que tú les pusiste. Los que no cambiaste tienen ahora nombres más claros. Mira estas tres cosas:

#### 1. Han cambiado los valores del estado

Si una automatización, un script, una plantilla o una tarjeta compara el estado del inversor, cambia el texto:

| Antes | Ahora |
|---|---|
| `Normal` | `normal` |
| `Offline` | `sleeping`, o `unavailable` si no responde de día |
| `Waiting` | `waiting` |
| `Not connected` | `not_connected` |
| `Error` | `error` |
| `Upgrading` | `upgrading` |

#### 2. Lo que no se sabe ya no es un cero

La versión antigua enseñaba ceros siempre que el inversor no respondía. Ahora, de día, todos los sensores pasan a no disponibles. De noche la potencia sigue siendo 0 W, pero las tensiones, las corrientes, la frecuencia y la temperatura no están disponibles. Mira [qué pasa de noche](README.es.md#qué-pasa-de-noche).

#### 3. La versión antigua puede haber dejado energía falsa en tus estadísticas

Al despertarse, el inversor dice por un momento que nunca ha producido nada. La versión antigua se lo creía, y entonces Home Assistant volvía a sumar de golpe la energía de toda la vida del inversor, muchas mañanas. El panel de Energía puede enseñar miles o millones de kWh que nunca existieron.

La versión nueva ya no lo hace, pero **lo que ya está guardado no se corrige solo**. Puede afectar a **Energía total**, **CO2 evitado** y **Tiempo en marcha total**. Para arreglarlo:

1. Haz una copia de seguridad.
2. Ve a **Configuración** > **Herramientas** > **Estadísticas** y busca el sensor.
3. Pulsa su icono **Suma de ajuste**.
4. Elige **Outliers** para ver los diez cambios más grandes, o elige la fecha y la hora. Los falsos se reconocen bien: son de primera hora de la mañana, y cada uno es más o menos tan grande como el contador entero.
5. Abre uno, escribe en **Nuevo valor** lo que se produjo de verdad en ese momento, que es 0 o casi 0, y elige **Ajustar**.
6. Haz lo mismo con los demás, uno por uno. Vuelve a elegir **Outliers** para ver los siguientes.

Si son demasiados, se puede hacer lo mismo con un programa: es la orden `recorder/adjust_sum_statistics` de la API WebSocket de Home Assistant. Si no te importa perder el historial de ese sensor, también puedes borrar sus estadísticas en la misma página, y empieza de nuevo.

En **Energía de hoy**, la versión antigua restaba la energía del día al volver a cero, así que algún día antiguo puede ser negativo. Se arregla de la misma forma.

### Nuevo

- **Potencia solar total**: lo que dan todas las placas, antes de las pérdidas del inversor. No es lo mismo que **Potencia actual**, que es lo que entrega el inversor. Mira [la diferencia](README.es.md#potencia-actual-o-potencia-solar-total).
- Potencia de cada entrada solar.
- Sensor **Última avería** y evento **Avería**, para recibir un aviso cuando el inversor apunta una avería.
- Señal WiFi del inversor, desactivada al principio.
- Textos en español y en inglés.
- La dirección, el usuario y la contraseña se pueden cambiar sin borrar el inversor. Si el router le da otra dirección, Home Assistant puede actualizarla él solo.
- Un aviso si en la dirección de tu inversor responde otro.
- Diagnósticos que puedes compartir, sin datos privados.

### Cambios

- Necesita Home Assistant 2026.12.3 o posterior.
- El inversor se identifica por su número de serie y no por su dirección.
- Ya no se crean los sensores de entradas solares, cadenas y fases que tu inversor no tiene. Si tenías alguno, Home Assistant dice que ya no se proporciona, y puedes borrarlo.
- La energía queda guardada, así que reiniciar Home Assistant de noche no la pierde.

### Arreglado

- La energía de hoy ya no resta lo producido al acabar el día.
- Un corte corto de la red ya no parece la noche.
- El dispositivo ya no cambia si Home Assistant arranca de noche.
