"""Descarga las estadísticas de visitas de GoatCounter y escribe sitio/panel/datos.json.

Necesita las variables de entorno GOATCOUNTER (el código de la cuenta, p. ej. «gasolinabaratahoy»)
y GOATCOUNTER_TOKEN (clave de la API con permiso de lectura). Sin ellas escribe un JSON
que le dice al panel que todavía no está configurado.
"""
import datetime as dt, json, os, time, urllib.parse, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(BASE, "sitio", "panel", "datos.json")
DIAS = 30


def api(codigo, token, ruta, **q):
    url = f"https://{codigo}.goatcounter.com/api/v0/{ruta}?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    for intento in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                time.sleep(0.3)  # límite de la API: 4 peticiones por segundo
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 and intento < 2:
                time.sleep(2)
                continue
            raise RuntimeError(f"{ruta}: HTTP {e.code} {e.read()[:150].decode('utf-8', 'replace')}")


FALLOS = []


def opcional(codigo, token, ruta, vacio, **q):
    """Las estadísticas secundarias no deben tumbar el panel si fallan."""
    try:
        return api(codigo, token, ruta, **q)
    except Exception as e:
        FALLOS.append(str(e)[:200])
        print("Aviso:", e)
        return vacio


def es_google(nombre):
    return "google" in (nombre or "").lower()


def main():
    codigo, token = os.environ.get("GOATCOUNTER"), os.environ.get("GOATCOUNTER_TOKEN")
    os.makedirs(os.path.dirname(SALIDA), exist_ok=True)
    info = {"generado": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")}
    try:
        info["paginas"] = open(os.path.join(BASE, "sitio", "sitemap.xml"), encoding="utf-8").read().count("<loc>")
    except OSError:
        info["paginas"] = None
    if not (codigo and token):
        info["configurado"] = False
        json.dump(info, open(SALIDA, "w", encoding="utf-8"))
        print("GoatCounter sin configurar: panel vacío")
        return

    hoy = dt.datetime.now(dt.timezone.utc).date()
    ini = hoy - dt.timedelta(days=DIAS - 1)
    rango = {"start": ini.isoformat(), "end": (hoy + dt.timedelta(days=1)).isoformat()}
    total = api(codigo, token, "stats/total", **rango)
    por_dia = {s["day"]: s.get("daily", 0) for s in total.get("stats", [])}
    dias = []
    for i in range(DIAS):
        d = ini + dt.timedelta(days=i)
        refs = opcional(codigo, token, "stats/toprefs", {}, start=d.isoformat(), end=(d + dt.timedelta(days=1)).isoformat(), limit=100)
        google = sum(r.get("count", 0) for r in refs.get("stats", []) if es_google(r.get("name")))
        dias.append({"d": d.isoformat(), "total": por_dia.get(d.isoformat(), 0), "google": google})
    hits = opcional(codigo, token, "stats/hits", {}, limit=20, **rango)
    refs = opcional(codigo, token, "stats/toprefs", {}, limit=10, **rango)
    locs = opcional(codigo, token, "stats/locations", {}, limit=10, **rango)
    info.update({
        "configurado": True, "dias": dias, "avisos": sorted(set(FALLOS))[:5],
        "paginas_top": [{"ruta": h.get("path"), "titulo": h.get("title"), "n": h.get("count", 0)} for h in hits.get("hits", [])],
        "referentes": [{"nombre": r.get("name") or "Directo / desconocido", "n": r.get("count", 0)} for r in refs.get("stats", [])],
        "paises": [{"nombre": l.get("name") or l.get("id"), "n": l.get("count", 0)} for l in locs.get("stats", [])],
    })
    json.dump(info, open(SALIDA, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"Estadísticas: {sum(d['total'] for d in dias)} visitas en {DIAS} días")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # el panel no debe romper la publicación de la web
        os.makedirs(os.path.dirname(SALIDA), exist_ok=True)
        json.dump({"configurado": True, "error": str(e)[:300],
                   "generado": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")}, open(SALIDA, "w", encoding="utf-8"))
        print("Error al leer GoatCounter:", e)
