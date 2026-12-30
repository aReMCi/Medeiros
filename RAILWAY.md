# Primera prueba de Medeiros en Railway

La aplicación web y MySQL van en el mismo proyecto de Railway. Solo la web necesita un dominio público. La base empieza vacía y los datos de tu equipo quedan en `local.db`. Usa datos de prueba para verificar el ingreso con celular y PIN.

## 1. Hacer el primer commit y publicar en GitHub

Desde la terminal de VS Code, en la carpeta **Medeiros**, revisa los archivos preparados y crea tu primer commit.

```bash
git status --short
git diff --cached --stat
git commit -m "Prepara Medeiros para pruebas en Railway con MySQL"
```

Si ya hiciste el commit, continúa con la publicación.

1. Abre la carpeta **Medeiros** que contiene `Dockerfile` y `railway.json`.
2. Pulsa **Ctrl + Shift + P**, busca **Publish to GitHub** o **Publicar en GitHub** e inicia sesión en el navegador.
3. Elige **repositorio privado** y un nombre disponible, por ejemplo `medeiros-portal`. Espera a que termine la publicación. [Instrucciones de VS Code](https://code.visualstudio.com/docs/sourcecontrol/repos-remotes).
4. En GitHub comprueba que la rama `main` contiene `app/`, `static/`, `alembic/`, `Dockerfile` y `railway.json` en la raíz. El archivo `.env.example` contiene ejemplos locales. Mantén fuera de GitHub tu `.env`, `local.db`, las copias de seguridad y los secretos.

Si prefieres la terminal, crea un [repositorio privado vacío](https://github.com/new) sin README, licencia ni .gitignore. Desde la carpeta del proyecto ejecuta estos comandos una sola vez, sustituyendo la URL por la tuya. Elige solo uno de los dos métodos de publicación. [Guía de GitHub](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github).

```bash
git remote add origin https://github.com/TU_USUARIO/medeiros-portal.git
git push -u origin main
```

## 2. Preparar el primer administrador

En la terminal de tu equipo, desde la carpeta del proyecto con el entorno virtual existente, ejecuta lo siguiente.

```bash
.venv/bin/python -m app.railway
```

Escribe el correo que usarás para administrar **Medeiros** y una contraseña nueva de 12 a 256 caracteres. El texto de la contraseña queda oculto mientras la escribes. Guarda la contraseña en tu gestor de contraseñas.

El comando imprime un bloque JSON entre llaves con la referencia a MySQL, la clave de sesión, las opciones de producción, tu correo y el hash de la contraseña. No modifica la base local. Copia el bloque completo, incluidas las llaves exteriores. **Trátalo como un secreto.** Pégalo únicamente en las variables del servicio web de Railway.

## 3. Crear los servicios en Railway

1. Abre [Railway](https://railway.com/dashboard) y elige **New Project → Empty Project**.
2. Pulsa **+ New → Database → MySQL**. Espera a que esté activo. Conserva el nombre `MySQL` para que funcione la referencia `${{MySQL.MYSQL_URL}}`. Deja la base en la red privada. [MySQL en Railway](https://docs.railway.com/databases/mysql).
3. En ese mismo proyecto, pulsa **+ New → GitHub Repo**. Autoriza el acceso al repositorio privado y selecciona la rama `main`. Si se ofrece **Add Variables**, elígelo. [Inicio rápido de Railway](https://docs.railway.com/quick-start).
4. En el servicio **web**, abre **Variables → RAW Editor**, elige JSON si aparece un selector y pega el bloque del paso 2. Descarta las sugerencias de `.env.example` para desarrollo local. Si cambiaste el nombre de MySQL, ajusta la referencia de `DATABASE_URL` al nombre real del servicio. [Variables y referencias](https://docs.railway.com/variables).
5. Guarda y pulsa **Deploy**. Si Railway intentó iniciar antes de que configuraras las variables, vuelve a desplegar la web. Deja el puerto y los comandos de inicio bajo la configuración del proyecto.
6. Espera a que el despliegue figure como activo. Railway ejecuta `python -m app.predeploy`. Al arrancar en Railway, la web también aplica cualquier migración pendiente y comprueba que existan las tablas y el administrador antes de admitir solicitudes. El mensaje `Base de datos de Medeiros lista.` confirma que completó este paso. [Pasos previos al despliegue](https://docs.railway.com/deployments/pre-deploy-command).
7. En el servicio web, abre **Settings → Networking → Public Networking → Generate Domain**. Si te pide puerto, usa el detectado por Railway. Copia la URL HTTPS. [Dominios de Railway](https://docs.railway.com/networking/public-networking).

## 4. Comprobar el portal

Agrega estas rutas al final del dominio generado.

| Ruta | Resultado esperado |
| --- | --- |
| `/health` | Muestra `ok`. |
| `/login?admin=true` | Permite entrar con el correo y la contraseña que elegiste en el paso 2. |
| `/admin/historico` | Permite al administrador consultar las suscripciones pausadas o vencidas. |
| `/login` | Permite entrar como cliente desde otra ventana privada. |

1. Crea un cliente ficticio con celular `00000001`. Copia el PIN permanente que se muestra una sola vez. Asígnale Netflix con `prueba@example.org` y Flujo TV con usuario `demo_tv`, con fecha de inicio de hoy y un mes pagado.
2. En una ventana privada, entra con el celular y el PIN generado. Comprueba que aparezcan los dos servicios. Cierra la sesión y vuelve a entrar con el mismo PIN.
3. Desactiva ambos servicios desde administración. Recarga el panel del cliente y verifica el mensaje «No tiene suscripciones vigentes». En **Histórico** podrás volver a activarlos.
4. Una vez confirmado el acceso del administrador, elimina solo `INITIAL_ADMIN_EMAIL` e `INITIAL_ADMIN_PASSWORD_HASH` de las variables de la web. Conserva `DATABASE_URL`, `SECRET_KEY`, `ENVIRONMENT` y `COOKIE_SECURE`. Aplica los cambios y comprueba que puedes volver a entrar y que sigue el cliente de prueba. El proceso respeta al administrador existente en los siguientes despliegues.

## Actualizaciones y diagnóstico

Con los [despliegues automáticos de GitHub](https://docs.railway.com/deployments/github-autodeploys) activos, los cambios que publiques en `main` volverán a desplegar la web. Conserva el mismo servicio MySQL para mantener los datos.

### Cambio de acceso para clientes existentes

Antes de publicar la versión con PIN, respalda MySQL y avisa a los clientes que ingresaban solo con su celular que deberán solicitar un PIN. Conserva la `SECRET_KEY` y la conexión a la misma base de datos. La migración `0006_customer_pins` se aplica con el despliegue y crea una tabla adicional. Las sesiones creadas con el celular como único dato dejan de funcionar. El ingreso de administración sigue usando correo y contraseña.

Entra en **Administración → Clientes**. Pulsa **Generar PIN** para cada cliente cuando esté listo y entrégaselo en privado tras verificar su identidad. El PIN de seis dígitos se muestra al generarlo y sirve para todas las sesiones hasta que el cliente lo cambie o uses **Restablecer PIN**. El cambio de `SECRET_KEY` requiere volver a emitir los PIN de todos los clientes.

Si ya se usaban PIN temporales, la migración `0007_permanent_pins` convierte en permanentes los vigentes y sin usar de clientes activos. Los PIN personales siguen funcionando. Si aparece **Requiere nuevo PIN**, usa **Restablecer PIN**.

### Error 1146 al entrar al panel

Si el registro indica `Table 'railway.users' doesn't exist`, la web ha consultado una base donde falta la tabla de usuarios.

1. En el servicio web **Medeiros → Variables**, confirma que `DATABASE_URL` apunta al MySQL correcto del mismo entorno. Si el servicio se llama `MySQL`, usa `${{MySQL.MYSQL_URL}}`. Si esperabas encontrar usuarios ya registrados en la nube, confirma primero que sea la base y el volumen originales.
2. Para el primer arranque verifica que sigan presentes `INITIAL_ADMIN_EMAIL` e `INITIAL_ADMIN_PASSWORD_HASH`. Si te faltan, ejecuta `.venv/bin/python -m app.railway` en tu equipo y copia solo esas dos variables. Conserva la clave de sesión y la referencia de conexión.
3. Despliega el último commit en el servicio web. En **Settings → Deploy**, el comando previo al despliegue debe ser `python -m app.predeploy`. Si Railway no cargó `railway.json`, puedes configurarlo manualmente en **Pre-Deploy Command**. El comando termina al preparar la base. Deja el inicio del servidor a cargo del Dockerfile.
4. Comprueba que `/health` devuelva `ok` y entra en `/login?admin=true`. Una base nueva tendrá las tablas `users`, `subscriptions`, `verification_requests`, `audit_events` y `alembic_version`.

Si el despliegue informa que faltan tablas después de migrar, revisa la base y el historial de migraciones antes de reintentar. Evita borrar el volumen, crear tablas a mano o cambiar `alembic_version`.

### Otras comprobaciones

| Problema | Qué revisar |
| --- | --- |
| No aparece el repositorio | En GitHub, comprueba que la aplicación de Railway tiene acceso a ese repositorio privado. |
| Error de `SECRET_KEY` o `DATABASE_URL` | Comprueba el bloque en el servicio web y el nombre de MySQL. La aplicación rechaza la clave de desarrollo y SQLite en Railway. |
| Falla el primer administrador | Vuelve a copiar las dos variables `INITIAL_ADMIN_*` completas. Si la cuenta ya existe, cambiar esas variables no cambia su contraseña. |
| La web no arranca | Abre **Deployments** y revisa los registros de construcción y del paso previo al despliegue. Comprueba que MySQL esté activo y que el servicio web use el Dockerfile de la raíz. |
| Los clientes locales no aparecen | Es lo esperado. Railway usa una base de prueba nueva. |

Revisa el consumo de la web y de MySQL en Railway durante la prueba. Si compartes registros para pedir ayuda, oculta las contraseñas, los datos de clientes, la cadena de conexión y las claves.
