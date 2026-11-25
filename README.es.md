# Dosely

[English](README.md) | Español

Dosely es un pequeño rastreador de medicamentos hecho con Flask. Mantiene tu lista de medicamentos ordenada, programa las dosis por hora y día de la semana, controla cuánto te queda y genera un informe sencillo para tus citas.

Es deliberadamente pequeño: sin notificaciones push, sin paneles adicionales y sin analíticas. Solo tu rutina, tu stock y un informe que puedes imprimir.

> Dosely solo registra lo que tú introduces. No diagnostica, no interpreta información de salud ni sustituye a tu médico o farmacéutico.

## Qué hace

- Muestra las dosis de hoy y te permite marcarlas como tomadas u omitidas.
- Controla el stock y avisa cuando un medicamento se está acabando, tanto en Today como en Medications.
- Permite varios horarios por medicamento, cada uno con su hora, días de la semana y cantidad.
- Cuenta el progreso por dosis, con las unidades como detalle secundario.
- Genera informes de adherencia por medicamento, día y momento del día.
- Actualiza automáticamente las dosis vencidas mientras Today está abierto.
- Exporta recordatorios como archivo `.ics` para tu calendario.
- Imprime un informe limpio para llevar a una cita.
- Funciona en móviles y con teclado.

## Cómo usarlo

1. Crea una cuenta.
2. Añade un medicamento con su concentración, forma, stock actual y uno o varios horarios. Define el umbral de stock bajo en días (7 por defecto).
3. Abre **Today** y marca cada dosis como tomada u omitida.
4. Revisa **Medications** para reponer stock, exportar tus horarios a un calendario o desactivar algo que ya no tomas.
5. Usa **Report** para elegir un rango de fechas, revisar la adherencia e imprimirla.

## Conviene saberlo

- **El progreso cuenta dosis, no unidades.** Una dosis de 2 comprimidos cuenta como una dosis; las unidades aparecen como detalle secundario.
- **Los nombres de usuario ignoran mayúsculas y acentos.** `Ana`, `ANA` y `ａｎａ` son una misma cuenta, y también `José` y `JOSÉ`. Se guardan en esa forma normalizada (tu nombre visible conserva sus mayúsculas).
- **Borrar la cuenta es permanente.** *Delete account* en el menú de la cuenta elimina tus medicamentos, horarios e historial de dosis. Cualquier otro navegador que siga con la sesión iniciada en esa cuenta se cierra en su siguiente petición.
- **Un medicamento nuevo empieza cuando lo añades.** Las dosis programadas antes, ese mismo día, no se esperan: no aparecen en Today ni cuentan como omitidas en el informe. Lo mismo vale para una hora nueva que añadas a un medicamento existente; si solo cambias la cantidad o los días de una hora que ya existía, esa dosis se queda como estaba.
- **Las dosis de ayer se pueden registrar hasta las 6:00.** Justo después de medianoche aparece una sección «Yesterday's doses» con las que siguen sin registrar (y las que registres desde medianoche, para poder deshacerlas). No cuentan para el progreso de hoy. Cambia `LATE_LOGGING_UNTIL` en `helpers.py` para mover el límite.
- **La desactivación empieza mañana.** Las dosis restantes de hoy siguen disponibles hasta medianoche y el historial permanece en los informes.
- **Las dosis registradas están protegidas.** Si editas un horario, no puedes eliminar ni mover una dosis ya registrada hoy hasta deshacerla en Today.
- **El stock sigue la dosis real.** Tomar una dosis descuenta lo que haya disponible; deshacerla devuelve exactamente esa cantidad, incluso si el stock era cero al tomarla.
- **Los avisos de stock bajo son por medicamento.** Cada medicamento tiene su propio umbral en días, visible en Today y en Medications, y el informe usa el mismo cálculo.
- **Las cantidades tienen un máximo de 100000** (stock, cantidad por dosis, reposición y días de aviso).

## Primeros pasos

Necesitas Python 3.12+ y Node.js 20+. Flowbite, Flatpickr y la fuente se cargan desde CDN, así que mantén conexión a internet para ver la interfaz completa.

```sh
git clone https://github.com/zyler-x/Dosely.git
cd Dosely
```

En Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
npm install
python init_db.py
```

En macOS o Linux:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm install
python init_db.py
```

`init_db.py` es opcional: la aplicación crea la base de datos en el primer arranque si no existe.

Inicia el vigilante de Tailwind en una terminal:

```sh
npm run css:watch
```

En otra terminal, define una clave secreta y ejecuta la aplicación.

PowerShell:

```powershell
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
flask --app app run --debug
```

macOS o Linux:

```sh
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
flask --app app run --debug
```

Abre <http://127.0.0.1:5000>, crea una cuenta y añade un medicamento.

## Configuración

| Variable | Propósito | Valor por defecto |
| --- | --- | --- |
| `SECRET_KEY` | Firma las sesiones y los tokens CSRF | Clave de desarrollo insegura |
| `PILLBOX_DB` | Ruta del archivo SQLite | `pillbox.db` en el directorio del proyecto |

La clave de reserva es solo para desarrollo local.

## Pruebas

```sh
python -m pip install -r requirements-dev.txt
python -m pytest
```

Las pruebas usan una base de datos temporal y un reloj congelado, así que nunca tocan `pillbox.db`. Cubren cuentas y acceso, nombres de usuario, stock, registro tardío, edición de horarios, la exportación al calendario y el borrado de cuentas.

## Estructura del proyecto

```text
app.py            Rutas, cuentas y exportación al calendario
helpers.py        Horarios, stock, dosis e informes
init_db.py        Creación de la base de datos y transacciones
templates/        Páginas Jinja y parciales compartidos
static/           CSS compilado, JavaScript e imágenes
schema.sql        Tablas de SQLite
assets/input.css  Punto de entrada de Tailwind
tests/            Suite de pytest (ver Pruebas)
```

## Notas

- **¿Los estilos no se actualizan?** Recompila `static/css/output.css` con `npx @tailwindcss/cli -i ./assets/input.css -o ./static/css/output.css`, o mantén `npm run css:watch` en ejecución.
- **¿El menú o el selector de hora no funciona?** Necesitan los recursos del CDN; comprueba tu conexión.
- **¿Quieres empezar de cero?** Elimina `pillbox.db` y `flask_session/`; la base de datos se recrea en el siguiente arranque.
- **¿Cambiaste el esquema?** Al arrancar se crean las tablas e índices que falten, pero no se modifican las tablas que ya existen. Si actualizas desde una versión anterior cuya base de datos no tiene las columnas nuevas (por ejemplo `schedules.start_time`), haz una copia de `pillbox.db` y añádelas a mano (`ALTER TABLE schedules ADD COLUMN start_time TEXT;`) o elimina `pillbox.db` para que se recree. Lo mismo vale para cualquier otro cambio en `schema.sql`.
- **¿Actualizas una base de datos con nombres de usuario duplicados?** Los nombres de usuario son únicos ignorando mayúsculas, así que una base de datos que contenga `ana` y `ANA` no puede arrancar. Renombra o elimina una de esas cuentas primero.
- Las contraseñas se guardan con hash, los formularios están protegidos con CSRF, las entradas tienen límites en el servidor y todo se queda en tu máquina. Define una `SECRET_KEY` real antes de publicarla en internet.
- Hecho con Flask, SQLite, Jinja, Tailwind CSS 4, Flowbite, Flatpickr y JavaScript sin frameworks.

Eso es todo. Dosely no te dice qué tomar: solo te ayuda a llevar el registro al día.
