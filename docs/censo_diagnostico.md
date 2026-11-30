# Diagnóstico Técnico del Censo de Fuentes RM

- **Fecha de diagnóstico:** 2026-11-29 19:16
- **Total fuentes evaluadas:** 24
- **Nivel A (`auto_http`):** 5
- **Nivel B (`auto_json_hidr`):** 1
- **Nivel C (`asistido`):** 18

## Resumen por Fuente

| ID | Fuente | Categoría | HTTP | Recomendación | Diagnóstico |
|---|---|---|---:|---|---|
| `portal_inmobiliario` | Portal Inmobiliario (Mercado Libre) | concentrador | 200 | **`auto_http`** | Nivel A: HTML limpio accesible con señales de avisos + JSON-LD |
| `toctoc` | TOCTOC | concentrador | 200 | **`auto_json_hidr`** | Nivel B: HTML accesible con __NEXT_DATA__ y datos de propiedades |
| `chilepropiedades` | Chilepropiedades | concentrador | 200 | **`auto_http`** | Nivel A: HTML limpio accesible con señales de avisos + JSON-LD |
| `goplaceit` | GoPlaceIt | concentrador | 200 | **`asistido`** | Nivel C: SPA JS sin SSR completo o sin avisos en HTML inicial -> flujo asistido |
| `yapo` | Yapo.cl | clasificados_particulares | 200 | **`asistido`** | Detectado desafío anti-bot/CAPTCHA -> usar flujo asistido |
| `doomos` | Doomos Chile | concentrador | 403 | **`asistido`** | HTTP 403 (protección o acceso restringido -> usar flujo asistido) |
| `mitula` | Mitula Inmuebles | concentrador | 401 | **`asistido`** | HTTP 401 (protección o acceso restringido -> usar flujo asistido) |
| `houm` | Houm | proptech | 200 | **`asistido`** | Nivel C: SPA JS sin SSR completo o sin avisos en HTML inicial -> flujo asistido |
| `assetplan` | Assetplan | proptech | 200 | **`auto_http`** | Nivel A: HTML limpio accesible con señales de avisos + JSON-LD |
| `bluehome` | Blue Home | proptech | 404 | **`asistido`** | HTTP 404 en URL de arriendo (revisar ruta o usar flujo asistido) |
| `remax` | RE/MAX Chile | corredora_tradicional | 200 | **`asistido`** | Nivel C: SPA JS sin SSR completo o sin avisos en HTML inicial -> flujo asistido |
| `fuenzalida` | Fuenzalida Propiedades | corredora_tradicional | 404 | **`asistido`** | HTTP 404 en URL de arriendo (revisar ruta o usar flujo asistido) |
| `procasa` | Procasa | corredora_tradicional | 200 | **`asistido`** | Nivel C: SPA JS sin SSR completo o sin avisos en HTML inicial -> flujo asistido |
| `century21` | Century 21 Chile | corredora_tradicional | 404 | **`asistido`** | HTTP 404 en URL de arriendo (revisar ruta o usar flujo asistido) |
| `engel_volkers` | Engel & Völkers Chile | corredora_tradicional | 404 | **`asistido`** | HTTP 404 en URL de arriendo (revisar ruta o usar flujo asistido) |
| `coldwell_banker` | Coldwell Banker Chile | corredora_tradicional | 404 | **`asistido`** | HTTP 404 en URL de arriendo (revisar ruta o usar flujo asistido) |
| `schumacher` | Schumacher Propiedades | corredora_tradicional | 404 | **`asistido`** | HTTP 404 en URL de arriendo (revisar ruta o usar flujo asistido) |
| `la_casa_de_juana` | La Casa de Juana | boutique_influencer | 200 | **`auto_http`** | Nivel A: HTML limpio accesible con señales de avisos (WordPress) + JSON-LD |
| `el_nido_propiedades` | El Nido Propiedades | boutique_influencer | 404 | **`asistido`** | HTTP 404 en URL de arriendo (revisar ruta o usar flujo asistido) |
| `mo_casas_boutique` | Mo Casas Boutique | boutique_influencer | 200 | **`asistido`** | Detectado desafío anti-bot/CAPTCHA -> usar flujo asistido |
| `casa_seis` | Casa Seis Propiedades | boutique_influencer | ERR | **`asistido`** | Timeout al conectar (>12s) -> flujo asistido |
| `monstera_properties` | Monstera Properties | boutique_influencer | 404 | **`asistido`** | HTTP 404 en URL de arriendo (revisar ruta o usar flujo asistido) |
| `isabel_jara` | Isabel Jara Propiedades | boutique_influencer | 200 | **`asistido`** | Nivel C: SPA JS sin SSR completo o sin avisos en HTML inicial -> flujo asistido |
| `bonta_propiedades` | Bontá Propiedades | boutique_influencer | 200 | **`auto_http`** | Nivel A: HTML limpio accesible con señales de avisos + JSON-LD |

## Criterio de Clasificación
- **`auto_http` (Nivel A):** HTML accesible directamente sin desafíos anti-bot y con contenido de propiedades visible.
- **`auto_json_hidr` (Nivel B):** Web moderna que entrega datos hidratados (`__NEXT_DATA__` / JSON-LD) sin bloqueo.
- **`asistido` (Nivel C):** Protección anti-bot, requerimiento de sesión (ej. Instagram), SPA vacía sin SSR o error HTTP. Se trabaja mediante accesos directos pre-filtrados y la bandeja `data/inbox/`.
