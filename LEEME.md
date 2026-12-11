# Gasolina Barata Hoy

Web con el precio de cada gasolinera, que se actualiza sola cada día con datos oficiales. Por ahora cubre México, con los datos de la CNE.

## Probarla en tu PC

```powershell
C:\Users\maria\AppData\Roaming\uv\python\cpython-3.12.16-windows-x86_64-none\python.exe generar.py --descargar
```

La web generada queda en `sitio/`.

## Publicarla gratis (GitHub Pages)

1. Crea una cuenta en github.com.
2. Crea un repositorio **público** que se llame exactamente `TU_USUARIO.github.io`. Tiene que llamarse así para que los enlaces funcionen sin dominio propio.
3. Sube esta carpeta a ese repositorio. Claude lo hace por ti: la primera vez se abre una ventana para iniciar sesión en GitHub.
4. En el repositorio, ve a **Settings → Pages → Source** y elige **GitHub Actions**.
5. Ve a **Settings → Secrets and variables → Actions → pestaña Variables → New variable**:
   - Name: `SITIO_URL`
   - Value: `https://TU_USUARIO.github.io`
6. En la pestaña **Actions → Actualizar web**, pulsa **Run workflow**. En unos 2 minutos la web está en `https://TU_USUARIO.github.io`.

Desde ese momento se actualiza sola todos los días a las 6:00 (hora de México), aunque tu PC esté apagado.

## Cuando tengas dominio propio

1. Cambia la variable `SITIO_URL` a `https://tudominio.com`.
2. En tu proveedor de dominio, apunta el DNS a GitHub Pages: 4 registros `A` (185.199.108.153, .109.153, .110.153, .111.153) y un `CNAME` de `www` a `TU_USUARIO.github.io`.
3. Da de alta la web en Google Search Console y envía `https://tudominio.com/sitemap.xml`.

## Archivos

- `generar.py`: descarga los precios y crea todas las páginas.
- `app.js`: buscador, «cerca de mí», orden de la tabla y mapa.
- `datos/geonames/`: lista de ciudades de México, para saber a qué ciudad pertenece cada gasolinera.
- `.github/workflows/actualizar.yml`: la actualización diaria automática.
