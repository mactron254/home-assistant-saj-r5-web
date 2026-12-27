# Protocolo web local del inversor SAJ R5

Observado el 2026-12-26 en un R5 trifásico con módulo WiFi integrado ("Wi-Fi Web Server
V1.1.2"). Sin contraseña, HTTP/1.0 (lwIP), y todas las lecturas funcionan con GET. No
envía `Content-Length`: una respuesta cortada no da error de red y solo se nota contando
los campos. De noche se apaga por completo. Muestras anónimas en `tests/fixtures/`.

Alguna vez contesta con una página distinta de la pedida (`wifi.php` devolvió los 35 campos
de `status/status.php`, una vez en unas 50 peticiones). No se sabe por qué; podría ser que
otro programa la pidiera a la vez. El número de campos y el formato bastan para notarlo.

**Solo lectura.** No tocar `admin`, `up/upgrade`, `guide`, `ap` ni `diag`.

## `status/status.php` (35 campos separados por comas)

`65535` significa que el canal no existe. Valor = entero / 10^decimales.

| Campo | Clave | Decimales | Unidad |
|---|---|---|---|
| 0 | sin identificar (vale 3) | - | - |
| 1 | total_generated | 2 | kWh |
| 2 | total_running_time | 1 | h |
| 3 | today_generated | 2 | kWh |
| 4 | today_running_time | 1 | h |
| 5, 7, 9 | pv1..3_voltage | 1 | V |
| 6, 8, 10 | pv1..3_current | 2 | A |
| 11-14, 15-18, 19-22 | pv1..3_strcurr1..4 | 2 | A |
| 23 | grid_connected_power | 0 | W |
| 24 | grid_connected_frequency | 2 | Hz |
| 25, 27, 29 | line1..3_voltage | 1 | V |
| 26, 28, 30 | line1..3_current | 2 | A |
| 31 | bus_voltage | 1 | V |
| 32 | device_temperature | 1 | °C |
| 33 | co2_emission_reduction | 1 | kg |
| 34 | running_state | - | 0 not_connected, 1 waiting, 2 normal, 3 error, 4 upgrading |

La web del propio inversor descarta cualquier respuesta que no tenga 35 campos.

## `info.php` (16 campos)

0 número de serie, 1 código de producto, 2 tipo, 3 subtipo (hexadecimal, W), 4 país,
5 normativa, 6 firmware de pantalla, 7 firmware maestro, 8 firmware esclavo (los tres
/1000), 9 arranque WiFi, 10 firmware WiFi (/1000), 11 servidor, 12-14 estado de
comunicaciones, 15 serie del módulo WiFi.

En el R5 probado tipo y subtipo valen `00` y `0000`: el modelo no se puede deducir de
ahí. Si la serie empieza por `R5`, usar "R5". Modelos que sí conoce la web:

- `11` / `03E8`: Sununo Plus 1K
- `11` / `05DC`: Sununo Plus 1.5K
- `11` / `07D0`: Sununo Plus 2K
- `11` / `09C4`: Sununo Plus 2.5K
- `11` / `0BB8`: Sununo Plus 3K
- `11` / `0FA0`: Sununo Plus 4K
- `11` / `1388`: Sununo Plus 5K
- `12` / `0BB8`: Sununo Plus 3K-M
- `12` / `0FA0`: Sununo Plus 4K-M
- `12` / `1388`: Sununo Plus 5K-M
- `12` / `1770`: Sununo Plus 6K-M
- `21` / `0FA0`: Suntrio Plus 4K
- `21` / `1388`: Suntrio Plus 5K
- `21` / `1770`: Suntrio Plus 6K
- `21` / `1F40`: Suntrio Plus 8K
- `21` / `2710`: Suntrio Plus 10K
- `21` / `2EE0`: Suntrio Plus 12K
- `21` / `3A98`: Suntrio Plus 15K
- `21` / `4268`: Suntrio Plus 17K
- `21` / `4E20`: Suntrio Plus 20K
- `21` / `61A8`: Suntrio Plus 25K
- `21` / `80E8`: Suntrio Plus 33K
- `21` / `9C40`: Suntrio Plus 40K
- `21` / `C350`: Suntrio Plus 50K
- `30` / `0BB8`: Sunfree 3K
- `30` / `0FA0`: Sunfree 4K
- `30` / `1388`: Sunfree 5K

## `wifi.php` (18 campos)

0 modo IP (0 DHCP, 1 manual), 1 seguridad, 2 velocidad, 3 señal en dBm, 4 enlace,
5 canal, 6 SSID, 7 IP, 8 puerta de enlace, 9 máscara, 10-11 DNS, 12 BSSID,
**13 MAC del inversor**, 14 SSID propio, 15 MAC propia, 16 IP propia, 17 máscara.
Contiene datos privados: usar solo los campos 3 y 13.

## `log.php?p=N` (10 averías por página, la más nueva primero)

La primera página es `p=1`; `p=0` y las páginas que no existen dan `n`.
`n` = vacío, `e` = error. Formato: `índice;AAAA-MM-DD HH:MM:SS,A,B,C;...`, donde A, B y
C son enteros de 32 bits. El bit `j` de cada uno corresponde al código en la posición `j`:

- A: `[33, 34, 35, 36, 37, 83, 84, 0, 38, 39, 40, 41, 42, 43, 0, 0, 45, 46, 47, 48, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 81]`
- B: `[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32]`
- C: `[50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 82]`

Un mismo corte suele quedar registrado dos veces con 1 s de diferencia.

### Códigos

- 1: Master Relay Error
- 2: Master EEPROM Error
- 3: Master Temperature High Error
- 4: Master Temperature Low Error
- 5: Master Lost Communication M<->S
- 6: Master GFCI Device Error
- 7: Master DCI Device Error
- 8: Master Current Sensor Error
- 9: Master Phase1 Voltage High
- 10: Master Phase1 Voltage Low
- 11: Master Phase2 Voltage High
- 12: Master Phase2 Voltage Low
- 13: Master Phase3 Voltage High
- 14: Master Phase3 Voltage Low
- 15: Master Phase1 Voltage 10Min High
- 16: Master Phase2 Voltage 10Min High
- 17: Master Phase3 Voltage 10Min High
- 18: Master Phase1 Frequency High
- 19: Master Phase1 Frequency Low
- 20: Master Phase2 Frequency High
- 21: Master Phase2 Frequency Low
- 22: Master Phase3 Frequency High
- 23: Master Phase3 Frequency Low
- 24: Master Phase1 No Grid Error
- 25: Master Phase2 No Grid Error
- 26: Master Phase3 No Grid Error
- 27: Master GFCI Error
- 28: Master Phase1 DCI Error
- 29: Master Phase2 DCI Error
- 30: Master Phase3 DCI Error
- 31: Master ISO Error
- 32: Master Bus Voltage Balance Error
- 33: Master Bus Voltage High
- 34: Master Bus Voltage Low
- 35: Master Phase1 Current High
- 36: Master Phase2 Current High
- 37: Master Phase3 Current High
- 38: Master HWBus Voltage High
- 39: Master HWPV1 Current High
- 40: Master HWPV2 Current High
- 41: Master HW Phase1 Current High
- 42: Master HW Phase2 Current High
- 43: Master HW Phase3 Current High
- 45: Master Fan1 Error
- 46: Master Fan2 Error
- 47: Master Fan3 Error
- 48: Master Fan4 Error
- 50: Slave Lost Communication between M<->S
- 51: Slave Phase1 Voltage Consis Error
- 52: Slave Phase2 Voltage Consis Error
- 53: Slave Phase3 Voltage Consis Error
- 54: Slave Phase1 Frequency Consis Error
- 55: Slave Phase2 Frequency Consis Error
- 56: Slave Phase3 Frequency Consis Error
- 57: Slave GFCI Consis Error
- 58: Slave Phase1 DCI Consis Error
- 59: Slave Phase2 DCI Consis Error
- 60: Slave Phase3 DCI Consis Error
- 61: Slave Phase1 Voltage High
- 62: Slave Phase1 Voltage Low
- 63: Slave Phase2 Voltage High
- 64: Slave Phase2 Voltage Low
- 65: Slave Phase3 Voltage High
- 66: Slave Phase3 Voltage Low
- 67: Slave Phase1 Frequency High
- 68: Slave Phase1 Frequency Low
- 69: Slave Phase2 Frequency High
- 70: Slave Phase2 Frequency Low
- 71: Slave Phase3 Frequency High
- 72: Slave Phase3 Frequency Low
- 73: Slave Phase1 No Grid Error
- 74: Slave Phase2 No Grid Error
- 75: Slave Phase3 No Grid Error
- 76: Slave PV1 Voltage High Error
- 77: Slave PV2 Voltage High Error
- 78: Slave PV1 Current High Error
- 79: Slave PV2 Current High Error
- 80: Slave PV3 Voltage High Error
- 81: Lost Communication D<->C
- 82: Slave PV3 Current High Error
- 83: Master Ground Error
- 84: Master PVInput Error

### Categorías propuestas para el evento

- `grid_outage`: 24-26, 73-75
- `grid_voltage`: 9-17, 51-53, 61-66
- `grid_frequency`: 18-23, 54-56, 67-72
- `residual_current`: 6, 27, 57
- `insulation`: 31, 83
- `temperature`: 3, 4
- `pv_input`: 39, 40, 76-80, 82, 84
- `internal`: el resto

## `status/chart.php` con `t=1..4` (no se usa por ahora)

`t=1`: hora inicial y 240 valores de potencia de hoy (cada 6 min). `t=2`: fecha y kWh/100
por día del mes. `t=3`: fecha y kWh/100 por mes del año. `t=4`: año y kWh/100 de los
últimos 6 años. Comprobado: la suma de los meses coincide con el año.

## Horario observado

Visto en dos anocheceres y dos amaneceres de diciembre (alturas del sol aproximadas):

- **Al amanecer** contesta por primera vez con el sol un poco por debajo del horizonte. Da una
  sola lectura con `not_connected` y **todos los contadores a 0, también los totales**. Pasa a
  `waiting` con los totales buenos y lo de hoy a 0, y a `normal` unos 50 min después, con el
  sol a unos 6 grados.
- **El segundo amanecer** contestó unos 8 min antes de salir el sol, calló otros 8 min y volvió.
  Pasó a `normal`, con 70 W, unos 23 min después de salir el sol.
- **Al anochecer** la potencia baja poco a poco. Con el sol a 1 grado pasa a `waiting`, con
  0 W y todos los contadores bien.
- **No se apaga de golpe**: unos 10 min después dejó de contestar durante 3 min y volvió en
  `waiting`. Por eso el estado puede pasar un par de veces entre `waiting` y `sleeping`.
- Con el sol a más de 1 grado siempre contestó. Los 10 grados que usa el
  coordinador dejan margen para días oscuros o tejados con sombra.
