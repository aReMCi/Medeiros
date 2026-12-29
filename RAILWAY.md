# Primera prueba de Medeiros en Railway

La aplicación web y MySQL van en el mismo proyecto de Railway. Solo la web necesita un dominio público. La base empieza vacía y los datos de tu equipo quedan en `local.db`. Usa datos de prueba, ya que el ingreso de clientes solo comprueba el número de celular.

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
6. Espera a que el despliegue figure como activo. Railway construye la imagen, aplica las migraciones, crea el administrador si todavía no existe y comprueba el acceso a la tabla de usuarios en `/health`. [Pasos previos al despliegue](https://docs.railway.com/deployments/pre-deploy-command).
7. En el servicio web, abre **Settings → Networking → Public Networking → Generate Domain**. Si te pide puerto, usa el detectado por Railway. Copia la URL HTTPS. [Dominios de Railway](https://docs.railway.com/networking/public-networking).

## 4. Comprobar el portal

Agrega estas rutas al final del dominio generado.

| Ruta | Resultado esperado |
| --- | --- |
| `/health` | Muestra `ok`. |
| `/login?admin=true` | Permite entrar con el correo y la contraseña que elegiste en el paso 2. |
| `/admin/historico` | Permite al administrador consultar las suscripciones pausadas o vencidas. |
| `/login` | Permite entrar como cliente desde otra ventana privada. |

1. Crea un cliente ficticio con celular `00000001`. Asígnale Netflix con `prueba@example.org` y Flujo TV con usuario `demo_tv`, con fecha de inicio de hoy y un mes pagado.
2. En una ventana privada, entra con ese número y comprueba que aparezcan los dos servicios.
3. Desactiva ambos servicios desde administración. Recarga el panel del cliente y verifica el mensaje «No tiene suscripciones vigentes». En **Histórico** podrás volver a activarlos.
4. Una vez confirmado el acceso del administrador, elimina solo `INITIAL_ADMIN_EMAIL` e `INITIAL_ADMIN_PASSWORD_HASH` de las variables de la web. Conserva `DATABASE_URL`, `SECRET_KEY`, `ENVIRONMENT` y `COOKIE_SECURE`. Aplica los cambios y comprueba que puedes volver a entrar y que sigue el cliente de prueba. El proceso respeta al administrador existente en los siguientes despliegues.

## Actualizaciones y diagnóstico

Con los [despliegues automáticos de GitHub](https://docs.railway.com/deployments/github-autodeploys) activos, los cambios que publiques en `main` volverán a desplegar la web. Conserva el mismo servicio MySQL para mantener los datos.

| Problema | Qué revisar |
| --- | --- |
| No aparece el repositorio | En GitHub, comprueba que la aplicación de Railway tiene acceso a ese repositorio privado. |
| Error de `SECRET_KEY` o `DATABASE_URL` | Comprueba el bloque en el servicio web y el nombre de MySQL. La aplicación rechaza la clave de desarrollo y SQLite en Railway. |
| Falla el primer administrador | Vuelve a copiar las dos variables `INITIAL_ADMIN_*` completas. Si la cuenta ya existe, cambiar esas variables no cambia su contraseña. |
| La web no arranca | Abre **Deployments** y revisa los registros de construcción y del paso previo al despliegue. Comprueba que MySQL esté activo y que el servicio web use el Dockerfile de la raíz. |
| Los clientes locales no aparecen | Es lo esperado. Railway usa una base de prueba nueva. |

Revisa el consumo de la web y de MySQL en Railway durante la prueba. Si compartes registros para pedir ayuda, oculta las contraseñas, los datos de clientes, la cadena de conexión y las claves.
