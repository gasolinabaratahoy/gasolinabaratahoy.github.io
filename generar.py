"""Genera la web estática de gasolineras baratas (por ahora: México).

Uso:  python generar.py [--descargar] [--max-ciudades N]
  --descargar      baja places.xml y prices.xml frescos de la CNE/CRE
  --max-ciudades   limita cuántas páginas de ciudad se generan (prototipo)
"""
import argparse, datetime as dt, html, json, math, os, re, shutil, unicodedata, urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
DATOS = os.path.join(BASE, "datos")
SALIDA = os.path.join(BASE, "sitio")
SITIO = {"nombre": "Gasolina Barata Hoy", "url": (os.environ.get("SITIO_URL") or "https://example.com").rstrip("/")}  # la URL real se pone en GitHub (variable SITIO_URL)
URL_MX = "https://publicacionexterna.azurewebsites.net/publicaciones/"
COMB = [("regular", "Magna (regular)"), ("premium", "Premium"), ("diesel", "Diésel")]
RANGO = (15.0, 40.0)        # precios fuera de esto se descartan como errores
RADIO_KM = 20               # distancia máx. de una gasolinera a su ciudad
MIN_EST = 3  # gasolineras mínimas para que una ciudad tenga página
TANQUE = 50                 # litros para calcular el ahorro


def slug(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def titulo(t):
    t = re.sub(r"\s+", " ", t).strip().title()
    for a, b in ((" S.A. De C.V.", " S.A. de C.V."), (" De ", " de "), (" Del ", " del "), (" Y ", " y "), (" La ", " la ")):
        t = t.replace(a, b)
    return t


def km(a, b, c, d):
    p = math.pi / 180
    h = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def esc(t):
    return html.escape(str(t), quote=True)


def precio(v):
    return f"${v:,.2f}"


# ---------- datos ----------
def descargar():
    for f in ("places", "prices"):
        urllib.request.urlretrieve(URL_MX + f, os.path.join(DATOS, f + ".xml"))


def cargar_estaciones():
    est = {}
    for p in ET.parse(os.path.join(DATOS, "places.xml")).getroot():
        try:
            x, y = float(p.findtext("location/x")), float(p.findtext("location/y"))
        except (TypeError, ValueError):
            continue
        if not (-118.5 < x < -86 and 14 < y < 33):  # fuera de México
            continue
        est[p.get("place_id")] = {"id": p.get("place_id"), "nombre": titulo(p.findtext("name") or "Gasolinera"),
                                  "permiso": p.findtext("cre_id") or "", "lat": y, "lon": x, "p": {}}
    for p in ET.parse(os.path.join(DATOS, "prices.xml")).getroot():
        e = est.get(p.get("place_id"))
        if not e:
            continue
        for g in p.findall("gas_price"):
            try:
                v = float(g.text)
            except (TypeError, ValueError):
                continue
            if RANGO[0] <= v <= RANGO[1]:
                e["p"][g.get("type")] = v
    return [e for e in est.values() if e["p"]]


def cargar_ciudades():
    estados = {}
    for l in open(os.path.join(DATOS, "geonames", "admin1CodesASCII.txt"), encoding="utf-8"):
        c = l.split("\t")
        if c[0].startswith("MX."):
            estados[c[0][3:]] = {"Mexico City": "Ciudad de México", "México": "Estado de México"}.get(c[1], c[1])
    ciudades = []
    for l in open(os.path.join(DATOS, "geonames", "mx.txt"), encoding="utf-8"):
        c = l.rstrip("\n").split("\t")
        pob, cod, nom = int(c[14] or 0), c[7], c[1]
        nom = re.sub(r"^(Delegación|Col\.|Colonia) ", "", nom).replace("Gustavo Adolfo Madero", "Gustavo A. Madero")
        # con página: cabeceras municipales/capitales, o localidades grandes (p. ej. alcaldías de la CDMX)
        ok = (cod in ("PPLA", "PPLA2") or (cod in ("PPL", "PPLX") and pob >= 50000 and not re.match(r"(Fraccionamiento|Parque Industrial|Unidad|Infonavit) ", nom))) \
            and "Readaptaci" not in nom and not (cod == "PPLC")
        ciudades.append({"nombre": nom, "lat": float(c[4]), "lon": float(c[5]),
                         "estado": estados.get(c[10], "México"), "pob": pob, "ok": ok})
    return ciudades


def asignar(estaciones, ciudades):
    """Cada gasolinera va a la ciudad más cercana dentro de RADIO_KM; si no, solo a su estado."""
    rejilla = defaultdict(list)
    for c in ciudades:
        rejilla[(int(c["lat"] * 4), int(c["lon"] * 4))].append(c)

    def cercana(e, filtro, radio):
        mejor, dm = None, radio
        ky, kx = int(e["lat"] * 4), int(e["lon"] * 4)
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                for c in rejilla.get((ky + dy, kx + dx), ()):
                    if filtro(c):
                        d = km(e["lat"], e["lon"], c["lat"], c["lon"])
                        if d < dm:
                            mejor, dm = c, d
        return mejor

    for e in estaciones:
        c = cercana(e, lambda c: c["ok"], RADIO_KM)
        e["ciudad"] = c
        e["estado"] = (c or cercana(e, lambda c: True, 200) or {"estado": None})["estado"]


def resumen(lista):
    r = {}
    for k, _ in COMB:
        v = sorted(((e["p"][k], e) for e in lista if k in e["p"]), key=lambda t: t[0])
        if v:
            r[k] = {"min": v[0][0], "min_est": v[0][1], "max": v[-1][0], "media": sum(x for x, _ in v) / len(v), "n": len(v)}
    return r


# ---------- plantilla ----------
COLOR = {"regular": "#16a34a", "premium": "#dc2626", "diesel": "#334155"}
CORTO = {"regular": "Magna", "premium": "Premium", "diesel": "Diésel"}
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]

CSS = """*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;font:16px/1.6 'Plus Jakarta Sans',system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#0f172a;background:#f4f6fb}
a{color:#2563eb;text-decoration:none}a:hover{text-decoration:underline}.wrap{max-width:1040px;margin:0 auto;padding:0 18px}
.top{position:sticky;top:0;z-index:50;background:rgba(255,255,255,.92);backdrop-filter:blur(10px);border-bottom:1px solid #e5e9f2}
.top .wrap{display:flex;align-items:center;justify-content:space-between;height:60px}
.logo{display:flex;align-items:center;gap:10px;font-weight:800;font-size:1.08rem;color:#0b1f33;letter-spacing:-.01em}.logo:hover{text-decoration:none}
.logo svg{width:32px;height:32px}.logo b{color:#f97316}.top nav a{color:#334155;font-weight:600;font-size:.92rem;margin-left:18px}
.hero{background:radial-gradient(1200px 400px at 85% -10%,#1e40af 0,transparent 60%),radial-gradient(800px 300px at 0% 120%,#9a3412 0,transparent 55%),#0b1f33;color:#fff;padding:26px 0 92px}
.hero.solo{padding-bottom:44px}.migas{font-size:.84rem;color:#94a3b8}.migas a{color:#cbd5e1}
.pill{display:inline-flex;align-items:center;gap:8px;margin:16px 0 8px;padding:5px 12px;border-radius:99px;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.16);font-size:.82rem;color:#e2e8f0}
.pill i{width:8px;height:8px;border-radius:50%;background:#22c55e;box-shadow:0 0 0 4px rgba(34,197,94,.25);animation:lat 2s infinite}
@keyframes lat{50%{box-shadow:0 0 0 7px rgba(34,197,94,0)}}
h1{font-size:clamp(1.7rem,4.2vw,2.7rem);line-height:1.12;letter-spacing:-.025em;margin:.15em 0 .3em;font-weight:800}h1 em{font-style:normal;color:#fb923c}
.sub{color:#cbd5e1;max-width:680px;margin:0;font-size:1.03rem}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:16px;margin:-64px 0 22px;position:relative}
.card{background:#fff;border-radius:18px;padding:18px 20px;box-shadow:0 10px 30px -12px rgba(15,23,42,.25),0 1px 0 #e5e9f2;border-top:5px solid var(--c);color:inherit}
.card .et{display:flex;align-items:center;gap:8px;font-size:.8rem;font-weight:700;text-transform:uppercase;letter-spacing:.06em;color:#64748b}
.card .et i{width:10px;height:10px;border-radius:3px;background:var(--c)}
.card .big{display:block;font-size:2.4rem;font-weight:800;letter-spacing:-.03em;line-height:1.15;margin:6px 0 2px}
.card .big small{font-size:.95rem;color:#64748b;font-weight:600;letter-spacing:0}.card .q{font-weight:600;font-size:.92rem;color:#1e293b}
.card .meta{font-size:.82rem;color:#64748b;margin-top:6px}.dif{display:inline-block;padding:1px 8px;border-radius:99px;background:#dcfce7;color:#166534;font-weight:700;font-size:.78rem}
a.card:hover{text-decoration:none;transform:translateY(-2px)}a.card{transition:transform .15s}
.ahorro{display:flex;gap:14px;align-items:center;background:linear-gradient(90deg,#fff7ed,#ffedd5);border:1px solid #fed7aa;border-radius:16px;padding:14px 18px;margin:0 0 26px;color:#7c2d12}
.ahorro .ic{font-size:1.7rem}.ahorro b{color:#c2410c;font-size:1.15rem}
h2{font-size:1.4rem;letter-spacing:-.02em;margin:34px 0 12px;font-weight:800}
.panel{background:#fff;border:1px solid #e5e9f2;border-radius:18px;overflow:hidden}
.barra{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:14px;border-bottom:1px solid #eef1f6;background:#fafbfe}
.barra span{font-size:.84rem;color:#64748b;font-weight:600;margin-right:4px}
.barra button{border:1px solid #d6dbe6;background:#fff;border-radius:99px;padding:7px 15px;cursor:pointer;font:600 .88rem/1 inherit;color:#334155;display:inline-flex;align-items:center;gap:7px}
.barra button i{width:9px;height:9px;border-radius:50%;background:var(--c)}.barra button.on{background:#0b1f33;color:#fff;border-color:#0b1f33}
.barra button.geo{margin-left:auto;border-color:#bfdbfe;color:#1d4ed8;background:#eff6ff}.barra button.geo.on{background:#1d4ed8;color:#fff}
table{width:100%;border-collapse:collapse}th,td{padding:11px 14px;text-align:left;border-bottom:1px solid #eef1f6;font-size:.94rem;vertical-align:middle}
th{font-size:.74rem;text-transform:uppercase;letter-spacing:.06em;color:#64748b;background:#fafbfe;font-weight:700}tbody tr:last-child td{border-bottom:0}
tbody tr:hover{background:#f8fafc}td.n,th.n{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
th.act,td.act{background:#f1f5ff}.pos{display:inline-grid;place-items:center;width:28px;height:28px;border-radius:50%;background:#eef1f6;color:#475569;font-weight:800;font-size:.8rem}
tr.podio:nth-child(1) .pos{background:#fbbf24;color:#78350f}tr.podio:nth-child(2) .pos{background:#cbd5e1;color:#1e293b}tr.podio:nth-child(3) .pos{background:#fdba74;color:#7c2d12}
.nom{font-weight:700;color:#0f172a}.ir{font-size:.8rem;font-weight:600;color:#2563eb}.km{font-size:.8rem;color:#64748b;margin-left:6px;font-weight:600}
.p{display:inline-block;padding:3px 9px;border-radius:8px;font-weight:700}.p.b{background:#dcfce7;color:#166534}.p.m{background:#f1f5f9;color:#334155}.p.c{background:#fee2e2;color:#991b1b}
.sin{color:#cbd5e1}#mapa{height:420px;border-radius:18px;border:1px solid #e5e9f2;background:#e8edf5}
.bar{position:relative;display:inline-block;min-width:92px;text-align:right}.bar s{position:absolute;right:calc(100% + 10px);top:50%;height:8px;margin-top:-4px;border-radius:9px;background:var(--c);opacity:.85;text-decoration:none}
.chips{display:flex;flex-wrap:wrap;gap:8px}.chips a{background:#fff;border:1px solid #e2e8f0;border-radius:99px;padding:7px 14px;font-weight:600;font-size:.9rem;color:#1e293b}
.chips a:hover{border-color:#f97316;color:#c2410c;text-decoration:none}.chips a em{font-style:normal;color:#16a34a;margin-left:6px;font-size:.84rem}
.faq details{background:#fff;border:1px solid #e5e9f2;border-radius:14px;margin-bottom:10px;padding:0 18px}
.faq summary{cursor:pointer;font-weight:700;padding:15px 0;list-style:none;display:flex;justify-content:space-between;gap:12px}
.faq summary::after{content:'+';color:#f97316;font-size:1.3rem;line-height:1}.faq details[open] summary::after{content:'−'}.faq p{margin:0 0 16px;color:#334155}
.buscar{position:relative;z-index:60;max-width:620px;margin-top:22px}.buscar .caja{display:flex;background:#fff;border-radius:16px;padding:6px;box-shadow:0 20px 40px -15px rgba(0,0,0,.5)}
.buscar input{flex:1;border:0;outline:0;font:inherit;font-size:1.05rem;padding:12px 14px;min-width:0;color:#0f172a;background:transparent}
.buscar .geo{border:0;background:#f97316;color:#fff;font:700 .92rem inherit;border-radius:12px;padding:0 16px;cursor:pointer;white-space:nowrap}
.buscar ul{position:absolute;left:0;right:0;top:calc(100% + 8px);background:#fff;border-radius:14px;list-style:none;margin:0;padding:6px;box-shadow:0 20px 40px -12px rgba(15,23,42,.35);z-index:20}
.buscar li a{display:flex;gap:10px;align-items:baseline;padding:10px 12px;border-radius:10px;color:#0f172a}.buscar li a:hover{background:#f1f5f9;text-decoration:none}
.buscar li span{color:#64748b;font-size:.85rem;flex:1}.buscar li em{font-style:normal;font-weight:700;color:#16a34a}.buscar .vacio{padding:12px;color:#64748b}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:-48px 0 10px;position:relative}
.stats div{background:#fff;border-radius:16px;padding:16px 18px;box-shadow:0 10px 30px -14px rgba(15,23,42,.25)}.stats b{display:block;font-size:1.6rem;font-weight:800;letter-spacing:-.02em}.stats span{color:#64748b;font-size:.85rem}
.paises{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px}.pais{background:#fff;border:1px solid #e5e9f2;border-radius:18px;padding:18px;color:inherit;display:block}
.pais .f{font-size:2rem}.pais b{display:block;font-size:1.1rem;margin-top:4px}.pais span{color:#64748b;font-size:.88rem}.pais.pronto{opacity:.55}
.pais:not(.pronto):hover{border-color:#f97316;text-decoration:none}
.ad{min-height:100px;margin:26px 0;border-radius:14px}.ad:empty{display:none}
footer{background:#0b1f33;color:#94a3b8;margin-top:60px;padding:34px 0;font-size:.86rem}footer b{color:#fff}
.flag{border-radius:4px;vertical-align:-3px;box-shadow:0 0 0 1px rgba(0,0,0,.08)}.pais .f .flag{width:40px;height:30px}
@media(max-width:640px){.stats{grid-template-columns:1fr 1fr}th,td{padding:10px 9px}.ocultar{display:none}.cards{gap:12px}.card .big{font-size:2rem}.barra button.geo{margin-left:0}.top nav{display:none}}"""

GC = os.environ.get("GOATCOUNTER", "").strip()
CONTADOR = (f'<script data-goatcounter="https://{GC}.goatcounter.com/count" async src="//gc.zgo.at/count.js"></script>' if GC else "")

ADS = os.environ.get("ADSENSE_CLIENT", "").strip()  # p. ej. ca-pub-1234567890123456 (variable de GitHub)
ADS_HEAD = (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={ADS}" crossorigin="anonymous"></script>' if ADS else "")

LOGO = ('<svg viewBox="0 0 32 32" aria-hidden="true"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#fb923c"/><stop offset="1" stop-color="#ea580c"/></linearGradient></defs>'
        '<rect width="32" height="32" rx="9" fill="url(#g)"/><path d="M16 6c-3.6 5-6.5 8.4-6.5 12a6.5 6.5 0 0 0 13 0C22.5 14.4 19.6 11 16 6z" fill="#fff"/>'
        '<path d="M13.2 19.2a2.9 2.9 0 0 0 2.9 2.9" stroke="#ea580c" stroke-width="1.8" fill="none" stroke-linecap="round"/></svg>')


def fecha_txt(d):
    return f"{d.day} de {MESES[d.month-1]} de {d.year}"


def hero(h1, sub, migas, fecha, solo=False, extra=""):
    m = " › ".join(f'<a href="/{r}">{esc(n)}</a>' if r is not None else esc(n) for n, r in migas) if len(migas) > 1 else ""
    return (f'<section class="hero{" solo" if solo else ""}"><div class=wrap><nav class=migas>{m}</nav>'
            f'<span class=pill><i></i>Actualizado hoy · {fecha}</span><h1>{h1}</h1><p class=sub>{sub}</p>{extra}</div></section>')


def buscador():
    return ('<div class=buscar data-buscar><div class=caja><input type=search placeholder="Escribe tu ciudad o municipio…" aria-label="Buscar ciudad" autocomplete=off>'
            '<button class=geo data-geo type=button>📍 Cerca de mí</button></div><ul hidden></ul></div>')


def pagina(titulo_, desc, ruta, hero_html, cuerpo, extra_head="", jsonld=None):
    canon = SITIO["url"] + "/" + ruta
    lds = jsonld if isinstance(jsonld, list) else ([jsonld] if jsonld else [])
    ld = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in lds)
    return f"""<!DOCTYPE html><html lang="es-MX"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(titulo_)}</title>
<meta name="description" content="{esc(desc)}"><link rel="canonical" href="{canon}"><meta name="theme-color" content="#0b1f33"><meta name="google-site-verification" content="VyffTCe951gEJ6sTU4wX0L2MLRdyNunCTXKMAERc4rQ">
<meta property="og:title" content="{esc(titulo_)}"><meta property="og:description" content="{esc(desc)}"><meta property="og:type" content="website">
<link rel="icon" href="data:image/svg+xml,{LOGO.replace('"', "'").replace('#', '%23')}">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;600;700;800&display=swap">
<link rel="stylesheet" href="/estilo.css">{ADS_HEAD}{extra_head}{ld}</head>
<body><header class=top><div class=wrap><a class=logo href="/">{LOGO}<span>Gasolina<b>Barata</b>Hoy</span></a><nav><a href="/mexico/"><img class=flag src="https://flagcdn.com/w40/mx.png" alt="" width=24 height=18> México</a></nav></div></header>
{hero_html}<main class=wrap>{cuerpo}</main>
<footer><div class=wrap><b>{esc(SITIO['nombre'])}</b> · Precios publicados por cada gasolinera ante la Comisión Nacional de Energía (CNE) de México.
Pueden cambiar durante el día: confirma en la estación antes de cargar.<br>© {dt.date.today().year} {esc(SITIO['nombre'])}</div></footer>
<script src="/app.js" defer></script>{CONTADOR}</body></html>"""


def nivel(v, lo, hi):
    if hi - lo < 0.01:
        return "m"
    t = (v - lo) / (hi - lo)
    return "b" if t <= .33 else ("m" if t <= .66 else "c")


def tabla_y_mapa(lista):
    rango = {k: (min(e["p"][k] for e in lista if k in e["p"]), max(e["p"][k] for e in lista if k in e["p"]))
             for k, _ in COMB if any(k in e["p"] for e in lista)}
    filas = []
    for i, e in enumerate(sorted(lista, key=lambda e: e["p"].get("regular", 99))):
        celdas = "".join(f'<td class=n data-v="{e["p"][k]}"><span class="p {nivel(e["p"][k], *rango[k])}">{precio(e["p"][k])}</span></td>' if k in e["p"]
                         else '<td class="n sin" data-v="999">—</td>' for k, _ in COMB)
        ir = f'https://www.google.com/maps/dir/?api=1&destination={e["lat"]},{e["lon"]}'
        filas.append(f'<tr data-lat="{e["lat"]:.5f}" data-lon="{e["lon"]:.5f}"><td><span class=pos>{i+1}</span></td>'
                     f'<td><div class=nom>{esc(e["nombre"])}</div><a class=ir href="{ir}" rel="nofollow noopener" target="_blank">Cómo llegar →</a><span class=km></span></td>{celdas}</tr>')
    botones = "".join(f'<button data-i="{i+2}" style="--c:{COLOR[k]}"{" class=on" if i == 0 else ""}><i></i>{CORTO[k]}</button>' for i, (k, _) in enumerate(COMB))
    cab = "".join(f'<th class=n>{CORTO[k]}</th>' for k, _ in COMB)
    return (f'<h2>Las {len(lista)} gasolineras, de la más barata a la más cara</h2><div class=panel>'
            f'<div class=barra id=tabs><span>Ordenar por</span>{botones}<button class=geo data-geo>📍 Más cerca de mí</button></div>'
            f'<table id=t><thead><tr><th style="width:44px">#</th><th>Gasolinera</th>{cab}</tr></thead><tbody>{"".join(filas)}</tbody></table></div>'
            f'<h2>Mapa de gasolineras</h2><div id=mapa></div>')


def tarjetas(r, ref=None):
    out = []
    for k, _ in COMB:
        if k in r:
            x = r[k]
            dif = f' <span class=dif>−{precio(x["media"] - x["min"])} vs media</span>' if x["media"] - x["min"] >= 0.01 else ""
            out.append(f'<div class=card style="--c:{COLOR[k]}"><div class=et><i></i>{CORTO[k]} más barata</div>'
                       f'<span class=big>{precio(x["min"])}<small> /litro</small></span><div class=q>{esc(x["min_est"]["nombre"])}</div>'
                       f'<div class=meta>Media {precio(x["media"])} · {x["n"]} gasolineras{dif}</div></div>')
    return '<div class=cards>' + "".join(out) + "</div>"


def ahorro(r, lugar):
    if "regular" not in r or r["regular"]["max"] - r["regular"]["min"] < 0.05:
        return ""
    x = r["regular"]
    return (f'<div class=ahorro><span class=ic>💰</span><div>Llenar un tanque de {TANQUE} litros de Magna en la gasolinera más barata de {esc(lugar)} '
            f'en lugar de la más cara te ahorra <b>{precio((x["max"] - x["min"]) * TANQUE)}</b>.</div></div>')


def faq(lugar, r, r_estado, estado):
    pares = []
    if "regular" in r:
        x = r["regular"]
        ahorro_ = (x["max"] - x["min"]) * TANQUE
        pares.append((f"¿Dónde está la gasolina más barata en {lugar}?",
                      f"Hoy la Magna más barata de {lugar} está en {x['min_est']['nombre']}, a {precio(x['min'])} por litro. "
                      f"La más cara cuesta {precio(x['max'])}: llenar un tanque de {TANQUE} litros en la más barata te ahorra {precio(ahorro_)}."))
        pares.append((f"¿Cuánto cuesta la gasolina Magna en {lugar} hoy?",
                      f"El precio medio de la Magna en {lugar} es de {precio(x['media'])} por litro, entre {x['n']} gasolineras."))
        if r_estado and "regular" in r_estado and estado != lugar:
            d = x["media"] - r_estado["regular"]["media"]
            comp = "más cara" if d > 0 else "más barata"
            pares.append((f"¿La gasolina en {lugar} es más cara que en el resto de {estado}?",
                          f"En {lugar} la Magna está {precio(abs(d))} {comp} que la media de {estado} ({precio(r_estado['regular']['media'])})."))
    if "premium" in r:
        x = r["premium"]
        pares.append((f"¿Cuánto cuesta la gasolina Premium en {lugar}?",
                      f"La Premium cuesta de media {precio(x['media'])} por litro. La más barata está en {x['min_est']['nombre']}, a {precio(x['min'])}."))
    if "diesel" in r:
        x = r["diesel"]
        pares.append((f"¿Cuál es el diésel más barato en {lugar}?",
                      f"{x['min_est']['nombre']}, a {precio(x['min'])} por litro. La media es de {precio(x['media'])}."))
    pares.append(("¿De dónde salen estos precios?",
                  "Son los precios que cada gasolinera reporta oficialmente a la Comisión Nacional de Energía (CNE). Los actualizamos todos los días."))
    cuerpo = "<h2>Preguntas frecuentes</h2><div class=faq>" + "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in pares) + "</div>"
    ld = {"@context": "https://schema.org", "@type": "FAQPage",
          "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in pares]}
    return cuerpo, ld


def tabla_barras(filas, cab):
    """filas: [(html_nombre, {k: valor}, extra_td)] -> tabla con barras de precio medio."""
    rangos = {k: (min(f[1][k] for f in filas if k in f[1]), max(f[1][k] for f in filas if k in f[1])) for k, _ in COMB if any(k in f[1] for f in filas)}
    out = []
    for nom, vals, extra in filas:
        tds = ""
        for k, _ in COMB:
            if k in vals:
                lo, hi = rangos[k]
                w = 8 + 52 * ((vals[k] - lo) / (hi - lo) if hi > lo else 0)
                tds += f'<td class="n{" ocultar" if k != "regular" else ""}"><span class=bar style="--c:{COLOR[k]}"><s style="width:{w:.0f}px"></s>{precio(vals[k])}</span></td>'
            else:
                tds += f'<td class="n sin{" ocultar" if k != "regular" else ""}">—</td>'
        out.append(f"<tr><td>{nom}</td>{extra}{tds}</tr>")
    ths = "".join(f'<th class="n{" ocultar" if k != "regular" else ""}">{CORTO[k]}</th>' for k, _ in COMB)
    return f'<div class=panel><table><thead><tr>{cab}{ths}</tr></thead><tbody>{"".join(out)}</tbody></table></div>'


def escribir(ruta, contenido):
    f = os.path.join(SALIDA, ruta) if ruta.endswith((".xml", ".txt", ".json", ".js", ".css")) or ruta == "CNAME" else os.path.join(SALIDA, ruta, "index.html")
    os.makedirs(os.path.dirname(f), exist_ok=True)
    open(f, "w", encoding="utf-8").write(contenido)


# ---------- generación ----------
def generar(max_ciudades=None):
    hoy = dt.date.today()
    fecha = fecha_txt(hoy)
    estaciones = cargar_estaciones()
    asignar(estaciones, cargar_ciudades())

    por_estado, por_ciudad = defaultdict(list), defaultdict(list)
    for e in estaciones:
        if e["estado"]:
            por_estado[e["estado"]].append(e)
        if e["ciudad"]:
            por_ciudad[(e["estado"], e["ciudad"]["nombre"])].append(e)
    ciudades = {k: v for k, v in por_ciudad.items() if len(v) >= MIN_EST}
    rank = sorted(ciudades, key=lambda k: -len(ciudades[k]))
    if max_ciudades:
        rank = rank[:max_ciudades]
    con_pagina = set(rank)
    r_pais = resumen(estaciones)
    res_c = {k: resumen(ciudades[k]) for k in rank}
    url_c = lambda k: f"/mexico/{slug(k[0])}/{slug(k[1])}/"

    if os.path.exists(SALIDA):
        shutil.rmtree(SALIDA, ignore_errors=True)  # OneDrive a veces bloquea carpetas
    os.makedirs(SALIDA, exist_ok=True)
    escribir("estilo.css", CSS)
    escribir("app.js", open(os.path.join(BASE, "app.js"), encoding="utf-8").read())
    escribir("ciudades.json", json.dumps([[k[1], k[0], url_c(k), len(ciudades[k]), round(res_c[k].get("regular", {}).get("min", 0), 2),
                                           round(ciudades[k][0]["ciudad"]["lat"], 3), round(ciudades[k][0]["ciudad"]["lon"], 3)] for k in rank],
                                         ensure_ascii=False, separators=(",", ":")))
    urls = [""]
    leaflet_pre = '<link rel="preconnect" href="https://unpkg.com">'

    # ciudades
    for (estado, ciudad) in rank:
        lista = ciudades[(estado, ciudad)]
        r, r_est = res_c[(estado, ciudad)], resumen(por_estado[estado])
        ruta = url_c((estado, ciudad))[1:]
        c0 = lista[0]["ciudad"]
        vecinas = sorted((k for k in con_pagina if k != (estado, ciudad)),
                         key=lambda k: km(c0["lat"], c0["lon"], ciudades[k][0]["ciudad"]["lat"], ciudades[k][0]["ciudad"]["lon"]))[:12]
        cf, ldf = faq(ciudad, r, r_est, estado)
        mag = f" Magna desde {precio(r['regular']['min'])}." if "regular" in r else ""
        chips = "".join(f'<a href="{url_c(k)}">{esc(k[1])}' + (f'<em>{precio(res_c[k]["regular"]["min"])}</em>' if "regular" in res_c[k] else "") + "</a>" for k in vecinas)
        h = hero(f"Gasolina más barata en <em>{esc(ciudad)}</em> hoy",
                 f"Comparamos los precios oficiales de {len(lista)} gasolineras de {esc(ciudad)}, {esc(estado)}. Encuentra la más barata y cómo llegar.",
                 [("Inicio", ""), ("México", "mexico/"), (estado, f"mexico/{slug(estado)}/"), (ciudad, None)], fecha)
        cuerpo = (f"{tarjetas(r)}{ahorro(r, ciudad)}<div class=ad><!-- anuncio --></div>{tabla_y_mapa(lista)}{cf}"
                  f"<h2>Gasolina barata en ciudades cercanas</h2><div class=chips>{chips}</div>")
        ld = [ldf, {"@context": "https://schema.org", "@type": "ItemList", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "item": {"@type": "GasStation", "name": e["nombre"],
             "geo": {"@type": "GeoCoordinates", "latitude": e["lat"], "longitude": e["lon"]}}}
            for i, e in enumerate(sorted(lista, key=lambda e: e["p"].get("regular", 99))[:20])]}]
        escribir(ruta, pagina(f"Gasolina más barata en {ciudad} hoy ({fecha}) | Magna, Premium y Diésel",
                              f"Compara hoy el precio de {len(lista)} gasolineras en {ciudad}, {estado}.{mag} Mapa, ranking y cómo llegar.",
                              ruta, h, cuerpo, leaflet_pre, ld))
        urls.append(ruta)

    # estados
    filas_estados = []
    for estado in sorted(por_estado):
        lista = por_estado[estado]
        r = resumen(lista)
        ruta = f"mexico/{slug(estado)}/"
        mias = sorted((k for k in con_pagina if k[0] == estado), key=lambda k: -len(ciudades[k]))
        cf, ldf = faq(estado, r, None, estado)
        tabla = tabla_barras([(f'<a href="{url_c(k)}"><b>{esc(k[1])}</b></a>', {q: v["min"] for q, v in res_c[k].items()},
                               f"<td class=n>{len(ciudades[k])}</td>") for k in mias],
                             "<th>Ciudad</th><th class=n>Gasolineras</th>") if mias else ""
        h = hero(f"Gasolina más barata en <em>{esc(estado)}</em> hoy",
                 f"{len(lista)} gasolineras de {esc(estado)} comparadas con los precios oficiales de hoy. Elige tu ciudad.",
                 [("Inicio", ""), ("México", "mexico/"), (estado, None)], fecha)
        cuerpo = (tarjetas(r) + ahorro(r, estado) + (f"<h2>Precio más barato por ciudad</h2>{tabla}" if mias else "")
                  + f"<div class=ad><!-- anuncio --></div>{cf}")
        escribir(ruta, pagina(f"Gasolina más barata en {estado} hoy ({fecha})",
                              f"Precio de la gasolina hoy en {estado}: compara {len(lista)} gasolineras por ciudad. Magna, Premium y Diésel.",
                              ruta, h, cuerpo, jsonld=ldf))
        urls.append(ruta)
        if "regular" in r:
            filas_estados.append((estado, r))

    # país
    tabla = tabla_barras([(f'<a href="/mexico/{slug(e)}/"><b>{esc(e)}</b></a>', {q: v["media"] for q, v in r.items()}, "")
                          for e, r in sorted(filas_estados, key=lambda x: x[1]["regular"]["media"])], "<th>Estado</th>")
    top = "".join(f'<a href="{url_c(k)}">{esc(k[1])}' + (f'<em>{precio(res_c[k]["regular"]["min"])}</em>' if "regular" in res_c[k] else "") + "</a>" for k in rank[:40])
    cf, ldf = faq("México", r_pais, None, "México")
    h = hero("Precio de la gasolina en <em>México</em> hoy",
             f"{len(estaciones):,} gasolineras comparadas por estado y ciudad con los datos oficiales de la CNE.",
             [("Inicio", ""), ("México", None)], fecha, extra=buscador())
    cuerpo = (f"{tarjetas(r_pais)}{ahorro(r_pais, 'México')}<h2>Precio medio por estado, del más barato al más caro</h2>{tabla}"
              f"<h2>Ciudades con más gasolineras</h2><div class=chips>{top}</div>{cf}")
    escribir("mexico/", pagina(f"Precio de la gasolina en México hoy ({fecha}) por estado y ciudad",
                               f"Gasolina más barata de México hoy: {len(estaciones):,} gasolineras comparadas. Magna, Premium y Diésel por estado y ciudad.",
                               "mexico/", h, cuerpo, jsonld=ldf))
    urls.append("mexico/")

    # portada
    h = ('<section class=hero><div class=wrap><span class=pill><i></i>Precios oficiales actualizados hoy · ' + fecha + '</span>'
         '<h1>Encuentra la gasolina <em>más barata</em> cerca de ti</h1>'
         '<p class=sub>Comparamos el precio de cada gasolinera de tu ciudad, todos los días, con datos oficiales. Gratis y sin registrarte.</p>'
         + buscador() + '</div></section>')
    stats = (f'<div class=stats><div><b>{len(estaciones):,}</b><span>gasolineras comparadas</span></div><div><b>{len(rank)}</b><span>ciudades</span></div>'
             f'<div><b>{precio(r_pais["regular"]["media"])}</b><span>Magna, media en México</span></div><div><b>Diario</b><span>actualización automática</span></div></div>')
    paises = ('<h2>Elige tu país</h2><div class=paises>'
              f'<a class=pais href="/mexico/"><span class=f><img class=flag src="https://flagcdn.com/w40/mx.png" alt="" width=24 height=18></span><b>México</b><span>{len(estaciones):,} gasolineras · Magna desde {precio(r_pais["regular"]["min"])}</span></a>'
              + "".join(f'<div class="pais pronto"><span class=f>{f}</span><b>{n}</b><span>Próximamente</span></div>'
                        for f, n in (("<img class=flag src=\"https://flagcdn.com/w40/es.png\" alt=\"\" width=24 height=18>", "España"), ("<img class=flag src=\"https://flagcdn.com/w40/ar.png\" alt=\"\" width=24 height=18>", "Argentina"), ("<img class=flag src=\"https://flagcdn.com/w40/cl.png\" alt=\"\" width=24 height=18>", "Chile"))) + "</div>")
    top = "".join(f'<a href="{url_c(k)}">{esc(k[1])}' + (f'<em>{precio(res_c[k]["regular"]["min"])}</em>' if "regular" in res_c[k] else "") + "</a>" for k in rank[:24])
    escribir("", pagina(f"{SITIO['nombre']}: la gasolina más barata de tu ciudad, hoy",
                        "Compara el precio de la gasolina en cada gasolinera de tu ciudad, actualizado a diario con datos oficiales.",
                        "", h, stats + paises + f"<h2>Ciudades más buscadas</h2><div class=chips>{top}</div>"))

    escribir("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
             + "".join(f"<url><loc>{SITIO['url']}/{u}</loc><lastmod>{hoy}</lastmod></url>" for u in urls) + "</urlset>")
    host = SITIO["url"].split("//")[-1].split("/")[0]
    if host and not host.endswith(("github.io", "example.com")):
        escribir("CNAME", host)  # dominio propio en GitHub Pages
    if ADS:
        escribir("ads.txt", f"google.com, {ADS.replace('ca-', '')}, DIRECT, f08c47fec0942fa0\n")
    escribir("panel/", open(os.path.join(BASE, "panel.html"), encoding="utf-8").read())
    escribir("robots.txt", f"User-agent: *\nAllow: /\nDisallow: /panel/\nSitemap: {SITIO['url']}/sitemap.xml\n")
    sin = sum(1 for e in estaciones if not e["ciudad"])
    print(f"{len(estaciones)} gasolineras con precio, {len(ciudades)} ciudades posibles, {len(rank)} generadas, "
          f"{len(por_estado)} estados, {sin} gasolineras sin ciudad, {len(urls)} URLs")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--descargar", action="store_true")
    a.add_argument("--max-ciudades", type=int)
    o = a.parse_args()
    if o.descargar:
        descargar()
    generar(o.max_ciudades)
