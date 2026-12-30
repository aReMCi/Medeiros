# Medeiros Servicios Digitales

MVP web para gestionar clientes, asignaciones de suscripción y solicitudes de soporte. Incluye roles de administrador y cliente, sesiones protegidas, control de acceso en backend, bitácora, limitación de frecuencia, MySQL 8 y migraciones Alembic.

**Primera prueba en Internet** · Sigue la [guía para publicar en GitHub y desplegar en Railway](RAILWAY.md). El entorno de prueba empieza con una base MySQL independiente de la base local.

> **Límite de seguridad y uso:** el portal no lee buzones para extraer códigos de Netflix, no guarda ni muestra códigos de autenticación de otras plataformas y no automatiza mecanismos de verificación. El cliente debe completar los pasos de acceso por el flujo oficial del proveedor; las solicitudes sensibles se derivan al administrador. La plataforma no guarda contraseñas de cuentas de streaming ni reemplaza los términos o controles del proveedor.

## Arquitectura

- **FastAPI** sirve páginas HTML con Jinja2 y recursos estáticos HTML/CSS.
- **SQLAlchemy 2** modela usuarios, suscripciones, solicitudes e historial de auditoría.
- **Alembic** aplica el esquema versionado de MySQL 8.
- **Acceso**. Los PIN de clientes y la contraseña del administrador se verifican con Argon2 mediante `pwdlib`. Las sesiones usan una cookie firmada, `HttpOnly`, `SameSite=Lax` y `Secure` configurable. Token CSRF en formularios.
- **Autorización:** todos los endpoints mutables exigen rol administrador cuando corresponde. El portal obtiene las suscripciones del cliente autenticado. Si tiene varias, comprueba que el servicio elegido esté activo y le pertenezca antes de crear la solicitud.
- **Limitación de frecuencia:** SlowAPI por IP más límite de solicitudes por cliente en base de datos.
- **Correo:** los campos OAuth del ejemplo son marcadores para una futura integración de notificaciones salientes. No están conectados en este MVP. Si se agregan Gmail API o Microsoft Graph, usar scopes mínimos de envío (`gmail.send` / `Mail.Send`), OAuth 2.0 y cifrado de tokens en reposo; no solicitar scopes de lectura de buzones ni procesar mensajes con códigos de acceso.

## Funciones incluidas

- El cliente ingresa con su celular y un PIN de seis dígitos de Medeiros. El administrador usa el enlace **Acceso de administrador** para ingresar con su correo y contraseña.
- El panel del cliente muestra solo las suscripciones activas, los períodos pagados y su historial de solicitudes. Si no tiene servicios activos, muestra «No tiene suscripciones vigentes».
- Solicitud de soporte simulada, con opción de derivación a revisión del administrador; no contiene campos para códigos o credenciales.
- Panel administrativo para registrar, editar, activar/desactivar clientes; registrar, editar, asignar y activar/desactivar suscripciones; actualizar estado y nota de solicitudes.
- Bitácora de eventos administrativos y de creación/actualización de solicitudes.
- Historial preservado mediante desactivación/archivo lógico, en vez de borrado destructivo.

## Requisitos locales

- Fedora Linux, Git y Docker Engine con Docker Compose plugin.
- MySQL Workbench es opcional; puede conectarse a MySQL del contenedor en `127.0.0.1:3306` si se publica el puerto localmente (por defecto no se publica).
- No se requiere instalar Python en el host para arrancar con Docker.

## Inicio rápido con Docker

1. Copia `.env.example` a `.env` y define secretos aleatorios, largos y únicos. Mantén el usuario y contraseña de `DATABASE_URL` sincronizados con `MYSQL_USER` y `MYSQL_PASSWORD`; codifica en URL los caracteres reservados o usa secretos URL-safe. Mantén `.env` fuera de Git.
2. Inicia el portal: `docker compose up --build -d`.
3. Crea las tablas: el contenedor web ejecuta `alembic upgrade head` al arrancar.
4. Crea el primer administrador de forma interactiva:

   ```sh
   docker compose exec web python -m app.seed_admin
   ```

5. Abre `http://localhost:8000/login?admin=true`, inicia sesión con el correo del administrador y registra cada cliente con nombre y celular. Asigna las suscripciones desde el mismo panel.
6. Revisa el estado del servicio en `http://localhost:8000/health`.

En desarrollo sin Docker, crea un entorno virtual, instala `requirements.txt`, prepara MySQL 8 y define `DATABASE_URL`; después ejecuta `alembic upgrade head`, `python -m app.seed_admin` y `uvicorn app.main:app --reload`.

## Acceso con celular y PIN

El administrador entra en `/login?admin=true` con su correo y contraseña. Los clientes entran en `/login` con su celular y un PIN de Medeiros de exactamente seis dígitos, incluidos los ceros iniciales.

1. Al crear un cliente, Medeiros genera un PIN aleatorio y permanente de seis dígitos. Para un cliente anterior sin PIN, abre **Administración → Clientes → Generar PIN**. Si falta su celular, agrégalo y guarda el cambio primero.
2. El administrador ve el PIN solo al generarlo. Verifica la identidad del cliente y usa **Copiar PIN** para compartirlo en privado. La aplicación no envía mensajes.
3. El cliente entra directamente al panel con su celular y el mismo PIN en cada visita. El PIN no caduca. Si desea cambiarlo, puede hacerlo desde **Cambiar PIN** con su PIN actual.
4. Si olvida el PIN o se cierra la pantalla antes de copiarlo, usa **Restablecer PIN → Confirmar y generar PIN**. Se genera otro PIN permanente, se invalida el anterior y se cierran las sesiones del cliente.

Después de cinco PIN incorrectos consecutivos, la cuenta queda bloqueada durante quince minutos. El número debe tener de 7 a 15 dígitos. Se admiten espacios, puntos, guiones, paréntesis y un signo + inicial. Si se registró con prefijo internacional, hay que incluir esos dígitos al ingresar.

### Actualizar una instalación anterior

La migración `0006_customer_pins` crea la tabla `customer_pins` y conserva los registros anteriores. Los clientes que ingresaban solo con el celular deben pedir su primer PIN al administrador. Sus sesiones anteriores dejan de dar acceso al panel. No hay un PIN predeterminado. Conserva la misma `SECRET_KEY` entre despliegues. Si cambias esa clave deberás volver a emitir los PIN, porque se usa para protegerlos además del hash de Argon2.

La migración `0007_permanent_pins` conserva los PIN personales y elimina el vencimiento de los PIN temporales vigentes y sin usar de clientes activos. Los temporales vencidos o ya usados siguen inhabilitados. Si ves **Requiere nuevo PIN**, pulsa **Restablecer PIN**.

Para la base SQLite local, respalda `local.db` y ejecuta estos comandos desde la carpeta del proyecto.

```bash
DATABASE_URL=sqlite:///./local.db .venv/bin/python -m alembic upgrade head
DATABASE_URL=sqlite:///./local.db .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

La revisión `0004_service_accounts` eliminó las contraseñas anteriores de los clientes de forma irreversible. Las copias históricas independientes requieren limpieza por separado.

## Registrar una o varias suscripciones

En **Administración**, pulsa **Nueva suscripción** y marca una o más opciones de **Cuenta**. Para Netflix, Disney, HBO MAX, YouTube y Spotify ingresa un correo válido y diferente por servicio para el mismo cliente. Para Flujo TV ingresa solo el nombre de usuario, sin @.

Al abrir el campo de correo puedes elegir una dirección que ya esté guardada en una suscripción de ese servicio, incluidas las del **Histórico**. También puedes escribir una dirección nueva. Solo los administradores ven estas sugerencias.

En **Asignar cliente**, escribe parte del nombre o del celular y elige una coincidencia. Si hay nombres repetidos, verifica el celular. Puedes usar las flechas y pulsar **Enter** para seleccionar. Si dejas el campo en blanco, la suscripción queda **Sin asignar**.

Indica **Fecha de inicio** y **Meses pagados**. El formulario muestra el vencimiento y el servidor vuelve a calcularlo al guardar. Cada servicio seleccionado crea un registro independiente con ese período. Para usar distintos períodos, registra los servicios por separado o abre **Editar** en la fila que quieras modificar. Puedes desactivar uno y mantener los demás.

Se suman meses naturales desde la fecha inicial. El 31 de enero de 2027 más un mes da el 28 de febrero y más dos meses da el 31 de marzo. Una suscripción programada se activa en la fecha de inicio y vence al comenzar la fecha calculada, según el calendario del servidor.

**Suscripciones** muestra las cuentas activas y programadas en pestañas por servicio. Las programadas aparecen en el panel del cliente a partir de la fecha de inicio. Escribe parte del nombre de un cliente para filtrar todas las pestañas y ver cuántas coincidencias hay en cada servicio. Borra la búsqueda para volver a ver todas las cuentas. El mismo filtro está disponible en **Histórico**.

El botón **Histórico** abre `/admin/historico`. Allí aparecen las suscripciones desactivadas y vencidas. Usa **Activar** para reanudar una pausada o **Editar período** para renovar una vencida. Cuando la suscripción esté habilitada y tenga un período vigente o futuro, volverá al listado principal. Cada suscripción conserva su registro original.

La migración `0005_flujo_username` agrega un campo para el usuario de Flujo TV. Si una cuenta anterior aparece con **Falta usuario** o **Falta correo**, abre **Editar** y completa el dato correspondiente.

La migración `0003_multiple_subscriptions` conserva los vencimientos anteriores y deja el inicio y los meses pendientes si se desconocen. En esas filas puedes dejar ambos campos vacíos para conservar el vencimiento previo o completar los dos para recalcularlo.

## Esquema principal

- `users` conserva el celular único del cliente, el correo del administrador, el rol, el estado y el hash de contraseña solo para el administrador.
- `customer_pins` conserva el hash del PIN, la versión de acceso, los intentos fallidos y el plazo de bloqueo.
- `subscriptions` guarda el servicio, el correo de la cuenta o el usuario de Flujo TV, el cliente asignado, la fecha de inicio, los meses pagados, el estado y el vencimiento. No se guardan contraseñas de proveedores.
- `verification_requests`: cliente, suscripción asociada, resumen no sensible, estado y nota administrativa. No hay columna de código.
- `audit_events`: actor, acción, entidad y fecha; evitar incluir secretos en los detalles operativos.

Cada cliente puede tener varias suscripciones. El soporte permite elegir entre las activas. Se conserva el límite de tres solicitudes por minuto y una solicitud abierta por cliente.

## Migraciones

- Aplicar: `alembic upgrade head`
- Crear una migración nueva después de cambiar los modelos: `alembic revision --autogenerate -m "descripcion"`
- Revertir una migración: `alembic downgrade -1`

Revisa las migraciones generadas antes de aplicarlas en producción. Realiza respaldos de MySQL antes de cualquier cambio de esquema.

## Pruebas

Instala las dependencias de desarrollo con `pip install -r requirements-dev.txt` y ejecuta `pytest`. La suite verifica autenticación requerida, aislamiento entre clientes, autorización del panel administrativo y que IDs de cliente/suscripción manipulados no cambien la asignación de una solicitud.

## Despliegue de prueba en Railway

La [guía de Railway](RAILWAY.md) explica cómo publicar el repositorio privado, crear MySQL y configurar el primer administrador. `railway.json` ejecuta `python -m app.predeploy` antes de iniciar el servicio y comprueba `/health`. Al arrancar en Railway, la web también comprueba las tablas en su propia conexión, aplica las migraciones pendientes y crea el primer administrador si falta. El contenedor usa el puerto `PORT` o el 8000 de forma predeterminada. Docker Compose sigue aplicando las migraciones al arrancar en local.

Mantén fuera del repositorio los secretos, las copias de bases de datos y el bloque generado por `python -m app.railway`. Antes de usar datos reales, verifica la titularidad del celular y prueba las copias de seguridad. El límite por IP se guarda en memoria y necesita almacenamiento compartido si se utilizan varias réplicas.

## Roadmap

1. Arquitectura, modelos relacionales y migración inicial: incluidos.
2. Roles, inicio de sesión, autorización y límites básicos: incluidos.
3. Administración de clientes y suscripciones: incluido.
4. Portal móvil del cliente y solicitudes de soporte simuladas: incluidos.
5. Pruebas automatizadas y revisión de seguridad antes de producción: pendiente.
6. Notificaciones salientes por Gmail API o Graph, con OAuth de mínimo privilegio: pendiente.
7. Configuración de prueba para Railway incluida. Falta comprobar el despliegue real y la operación continua.

No se incluyen WhatsApp, catálogo comercial, pagos ni otras plataformas.
