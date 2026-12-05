# Guía de Configuración Única: Correo Diario + Sincronización PC↔Celular en Google Sheets (\$0)

Todo el código ya está integrado en tu repositorio. Solo necesitas hacer esta configuración **una sola vez** (~5–10 minutos) para activar:
1. **Correo diario automático a las ~09:00 AM (Chile)** con las nuevas propiedades de tus 6 comunas separadas por **Departamentos** y **Casas** (+ bajadas de precio, o *"Sin propiedades nuevas por hoy"*).
2. **Sincronización en tiempo real PC ↔ Celular** en tu Google Sheet privado (pestaña `Estados`) + espejo diario automático de tus propiedades activas (pestaña `Propiedades_Activas`).

> **Seguridad:** Como tu repositorio de GitHub Pages es público, **ninguna contraseña, PIN ni dirección de correo queda escrita en el código**. Todo se guarda en **GitHub Secrets** (encriptados).

---

## Parte 1: Activar el Correo Diario (Gmail SMTP + GitHub Secrets)

### 1.1 Crear Contraseña de Aplicación en Gmail
1. Entra con tu cuenta de Google a [myaccount.google.com/security](https://myaccount.google.com/security) y verifica que tengas **Verificación en 2 pasos** activada.
2. Entra a [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords).
3. Crea una contraseña nueva llamada **`Propiedades RM`** → Google te mostrará una clave de **16 letras** (ej. `abcd efgh ijkl mnop`). Cópiala sin espacios (`abcdefghijklmnop`).

### 1.2 Cargar los 3 Secretos en GitHub
Ve a tu repositorio en GitHub: **Settings → Secrets and variables → Actions → New repository secret** y agrega estos 3 secretos:

| Nombre del Secret | Valor |
|---|---|
| `SMTP_USER` | Tu correo Gmail remitente (ej. `moralesquirozcarlos@gmail.com`) |
| `SMTP_APP_PASSWORD` | La contraseña de aplicación de 16 letras (sin espacios) |
| `EMAIL_TO` | Lista de destinatarios separados por coma (ej. `moralesquirozcarlos@gmail.com,vemoralesco@gmail.com`) |

---

## Parte 2: Crear tu Google Sheet + Micro-Backend de Sincronización

### 2.1 Desplegar el Apps Script
1. Crea un Google Sheet nuevo en [sheets.new](https://sheets.new) y nómbralo **`Seguimiento Propiedades RM`**.
2. En el menú superior, haz clic en **Extensiones → Apps Script**.
3. Borra el contenido inicial (`function myFunction()...`) y pega completo el contenido de `docs/google_apps_script_sync.js`.
4. En la línea `const SECRET_TOKEN = "MI_PIN_SECRETO_AQUI";`, reemplaza `MI_PIN_SECRETO_AQUI` por un PIN o clave privada tuya (ej. `RM2026-MiClaveSegura`). Guarda con **Ctrl+S**.
5. Haz clic arriba a la derecha en **Implementar → Nueva implementación**:
   - Tipo: **Aplicación web**
   - Ejecutar como: **Yo**
   - Quién tiene acceso: **Cualquier persona** *(solo quien tenga tu `SECRET_TOKEN` puede leer o escribir)*
   - Haz clic en **Implementar**, autoriza los permisos en tu cuenta Google y copia la **URL de la aplicación web** (termina en `/exec`).

### 2.2 Conectar GitHub Actions con tu Google Sheet (2 Secretos más)
En **GitHub → Settings → Secrets and variables → Actions → New repository secret**, agrega:

| Nombre del Secret | Valor |
|---|---|
| `GSHEET_SYNC_URL` | La URL `/exec` que te dio Apps Script |
| `GSHEET_SYNC_TOKEN` | El mismo PIN que pusiste en `SECRET_TOKEN` |

*(Con esto, cada corrida automática de GitHub Actions leerá tus `descartadas`/`interesantes` desde el Sheet y actualizará automáticamente la pestaña **`Propiedades_Activas`**).*

---

## Parte 3: Conectar tu PC y tu Celular (10 segundos, una sola vez)

1. Abre tu visor en línea: **https://carlosmoralesq.github.io/busqueda-propiedades-rm/**
2. Haz clic en el botón **`☁️ Sync Nube`** arriba a la derecha.
3. Pega tu **URL `/exec`** y tu **PIN secreto** → clic en **Guardar y sincronizar**.
4. Repite ese mismo paso 1 sola vez en el navegador de tu celular.

¡Listo! Desde ese momento:
- Todo estado (`interesante`, `contactada`, `visitada`, `descartada`) y nota que escribas en tu celular aparece al recargar en tu PC (y viceversa), y queda visible en la pestaña **`Estados`** de tu Google Sheet.
- Todos los días en la mañana (~09:00 Chile) recibirás el correo resumen en ambas cuentas.
- Para probar el envío del correo de inmediato cuando cargues los secretos, ve a **GitHub → Actions → Actualizar Propiedades RM y Publicar Visor → Run workflow** y marca la casilla **`enviar_correo: true`**.
