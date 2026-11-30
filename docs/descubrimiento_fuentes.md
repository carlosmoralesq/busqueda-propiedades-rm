# Proceso de Descubrimiento Continuo de Fuentes (RM)

Una de las principales ventajas de este sistema es separar el **descubrimiento y curación de fuentes** (Pista A) de la **ejecución recurrente de búsquedas** (Pista B).

## Ciclo de Vida de una Fuente

1. **Descubrimiento (`candidata`)**: Encuentras un nuevo sitio web, una corredora local de San Miguel o Peñalolén, o una cuenta de Instagram tipo *La Casa de Juana*.
2. **Registro rápido**: La agregas al censo desde la terminal:
   ```powershell
   .\.venv\Scripts\python.exe src/main.py add-source --id mi_corredora --nombre "Mi Corredora" --categoria boutique_influencer --url "https://ejemplo.cl/arriendo" --instagram "@micorredora"
   ```
3. **Diagnóstico técnico (`census-check`)**: El sistema evalúa automáticamente si la web responde con HTML limpio (Nivel A), JSON embebido (Nivel B) o requiere flujo asistido (Nivel C):
   ```powershell
   .\.venv\Scripts\python.exe src/main.py census-check
   ```
4. **Decisión (Principio 80/20)**:
   - Si tiene propiedades exclusivas o buena cobertura en tus comunas prioritarias → cambiar `estado_censo: activa` en `config/censo_fuentes.yaml`.
   - Si publica exactamente lo mismo que ya aparece en concentradores → dejar como `pausada` o `descartada` para evitar ruido.

## Dónde Descubrir Nuevas Fuentes en la Región Metropolitana

1. **Directorios gremiales**: [ACOP / COPROCHI](https://www.acop.cl) para identificar corredoras tradicionales por comuna (muy útil para **San Miguel**, **La Reina** y **Peñalolén**, donde muchas corredoras locales tienen gran cartera de casas).
2. **Ingeniería inversa desde avisos buenos**: Cada vez que encuentres una propiedad atractiva en Portal Inmobiliario o TOCTOC, revisa el nombre de la corredora que la publicó y busca su sitio web directo (muchas veces publican ahí 24-48h antes o tienen propiedades adicionales).
3. **Instagram / TikTok**: Ejecutar periódicamente las búsquedas de hashtags configuradas en `config/censo_fuentes.yaml` (`python src/main.py discover-guide`) para detectar nuevas cuentas boutique y revisar si tienen sitio web propio en su biografía.
