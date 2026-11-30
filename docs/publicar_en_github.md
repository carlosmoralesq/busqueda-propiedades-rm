# Cómo Publicar el Buscador En Línea Gratis (GitHub Actions + GitHub Pages)

Con esta configuración el sistema **corre solo en la nube 2 veces al día** (mañana y tarde) y también tiene un botón para actualizarlo manualmente cuando quieras — **sin volver a ejecutar `main.py` en tu PC**. Además, al servirse sobre **HTTPS**, **OpenStreetMap funciona nativamente sin error 403**, puedes abrir el visor desde el celular o PC, descargar el Excel/CSV directo desde la web y guardar tus estados/notas en el navegador.

---

## Pasos (toma ~5 minutos, una sola vez)

### Paso 1: Crear un repositorio en GitHub
1. Entra a [github.com/new](https://github.com/new) con tu cuenta de GitHub.
2. Ponle un nombre, por ejemplo: `busqueda-propiedades-rm`.
3. Déjalo como **Public** *(requerido para GitHub Pages en el plan gratuito de GitHub; no contiene datos personales ni contraseñas, solo tu búsqueda de arriendos)*.
4. Haz clic en **Create repository** (sin agregar README ni `.gitignore` porque ya están listos en tu carpeta).

### Paso 2: Subir el proyecto (dos opciones)

#### Opción A (recomendada, si instalas Git o desde terminal):
```powershell
winget install --id Git.Git -e --source winget
```
*(Cierra y reabre la terminal después de instalar Git, luego ejecuta en `Busqueda_propiedades`):*
```powershell
git init -b main
git add .
git commit -m "Inicio sistema busqueda propiedades RM"
git remote add origin https://github.com/TU_USUARIO/busqueda-propiedades-rm.git
git push -u origin main
```

#### Opción B (sin instalar nada en tu PC, 100% web):
1. En tu repositorio recién creado, haz clic en **"uploading an existing file"**.
2. Arrastra las carpetas `config/`, `data/`, `docs/`, `output/`, `src/`, `tests/`, `.github/`, y los archivos `requirements.txt`, `.gitignore` y `README.md` *(NO subas `.venv/`)*.
3. Haz clic en **Commit changes**.

### Paso 3: Activar GitHub Pages (1 clic)
1. En tu repositorio en GitHub, ve a **Settings** → **Pages** (menú izquierdo).
2. En **Build and deployment → Source**, elige **GitHub Actions**.
3. Ve a la pestaña **Actions** → haz clic en **Actualizar Propiedades RM y Publicar Visor** → botón **Run workflow** → **Run workflow**.

### Paso 4: ¡Listo!
En ~2 minutos tendrás tu sitio en línea permanente en:
`https://TU_USUARIO.github.io/busqueda-propiedades-rm/`

---

## Cómo usarlo en el día a día (100% online)
- **Se actualiza solo:** todos los días a las ~09:00 y ~19:00 hora de Chile (también puedes presionar **Actions → Run workflow** cuando quieras).
- **Cambiar presupuesto, comunas o agregar una propiedad manual (Instagram/Yapo/Houm):** puedes editar `config/perfil_busqueda.yaml` o `data/inbox/manual.csv` **directamente desde la web de GitHub** (ícono del lápiz); al guardar, GitHub Actions corre solo y actualiza tu página web y Excel automáticamente.
- **Tus estados y notas (`interesante`, `contactada`, `descartada`):** se guardan automáticamente en tu navegador (`localStorage`), y puedes usar **Exportar / Importar notas** en el encabezado para llevarlas entre PC y celular.
