# Sistema de Búsqueda de Propiedades RM (Arriendo)

Flujo ordenado, híbrido y repetible para buscar y hacer seguimiento de propiedades en arriendo en la **Región Metropolitana (Chile)**.

## Reglas de Búsqueda Configuradas (`config/perfil_busqueda.yaml`)

- **Camino Casas:** arriendo máximo **\$1.300.000 CLP**.
- **Camino Departamentos:** arriendo máximo **\$1.100.000 CLP** (gasto común referencial **\$200.000 CLP** si el aviso no lo informa; si viene informado, se calcula el total real).
- **Precios siempre en CLP** (conversión automática diaria desde UF vía `mindicador.cl`).
- **Regla *null-safe*:** el único parámetro intransable es el **precio**. Se exigen **3+ dormitorios**, **75+ m² útiles**, **estacionamiento** y **bodega**, pero si algún aviso omite alguno de esos datos, **se incluye igual** con una marca visual para revisarlo.
- **Priorización geográfica:** **Providencia, Ñuñoa (`nunoa`), Las Condes, San Miguel, La Reina y Peñalolén (`penalolen`)** aparecen primero; el resto de la RM **no se descarta**.
- **Google Maps y Mapa Interactivo:** cada propiedad genera enlace directo a Google Maps (por coordenada exacta, calle o comuna) y se visualiza en el mapa del tablero `output/dashboard.html`.

---

## Pista A: Preparación y Descubrimiento de Fuentes (Esporádico)

1. **Ver semillas para descubrir nuevas fuentes RM:**
   ```powershell
   .\.venv\Scripts\python.exe src\main.py discover-guide
   ```
2. **Agregar una nueva fuente encontrada (corredora o cuenta Instagram):**
   ```powershell
   .\.venv\Scripts\python.exe src\main.py add-source --id nueva_corredora --nombre "Nueva Corredora" --categoria boutique_influencer --url "https://ejemplo.cl/arriendo" --instagram "@cuenta"
   ```
3. **Diagnosticar accesibilidad técnica del censo (Nivel A/B automático vs. Nivel C asistido):**
   ```powershell
   .\.venv\Scripts\python.exe src\main.py census-check
   ```
   Genera el reporte en `docs/censo_diagnostico.md` y actualiza `config/censo_fuentes.yaml`.

---

## Pista B: Flujo Recurrente (Ejecución Repetitiva)

1. **Ejecutar actualización completa** (o hacer doble clic en `ejecutar_actualizacion.bat`):
   ```powershell
   .\.venv\Scripts\python.exe src\main.py run
   ```
   Actualiza la UF del día, consulta los conectores automáticos activos (`Portal Inmobiliario`, `TOCTOC`, `Chilepropiedades`, `La Casa de Juana`), procesa tu bandeja asistida `data/inbox/manual.csv`, detecta **nuevas**, **cambios de precio** y **posibles duplicados**, y actualiza:
   - `output/dashboard.html` (visor web + mapa interactivo + accesos rápidos 1-clic)
   - `output/propiedades.xlsx` (Excel con 4 hojas: Activas, Novedades, Auditoría e Historial de Precios)
   - `output/propiedades.csv`

2. **Agregar una propiedad manualmente (ej. vista en Instagram, Houm o Yapo):**
   ```powershell
   .\.venv\Scripts\python.exe src\main.py add-url "https://www.instagram.com/p/..." --comuna "Ñuñoa" --tipo departamento --precio 1050000 --gc 180000 --dorms 3 --m2 85 --estac 1 --bodega si --run
   ```

3. **Abrir el visor web en modo interactivo** (para guardar estados `interesante` / `contactada` / `descartada` y notas directo en SQLite):
   ```powershell
   .\.venv\Scripts\python.exe src\main.py serve
   ```
   Luego abre `http://127.0.0.1:8765` en tu navegador.
