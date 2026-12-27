"""Visitas de los dos últimos shorts de «Qué hay de nuevo» en YouTube, Instagram y TikTok → visitas.json.

Uso: python3 visitas/leer.py anterior.json nuevo.json
Cada red se lee por su API oficial si está su clave; Instagram y TikTok, si no, por Buffer (se actualiza una vez al día).
Lo que falla o no tiene clave conserva la última lectura, con su hora. No escribe nada si no toca leer.
Los registros son públicos: nunca se imprime una respuesta, una dirección con clave ni el texto de un error.
"""
import json, os, re, sys, unicodedata, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

CANAL = "UCzqGyH-yPvACFNIcNP1dx0Q"
REDES = ("instagram", "tiktok", "youtube")
SEGUIDO = timedelta(hours=3, minutes=10)   # tras una subida se lee en cada pase; después, una vez por hora
AHORA = datetime.now(timezone.utc)


def pedir(url, params=None, cabeceras=None, cuerpo=None, formulario=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    h = dict(cabeceras or {}); datos = None
    if cuerpo is not None:
        datos = json.dumps(cuerpo).encode(); h["Content-Type"] = "application/json"
    if formulario is not None:
        datos = urllib.parse.urlencode(formulario).encode(); h["Content-Type"] = "application/x-www-form-urlencoded"
    with urllib.request.urlopen(urllib.request.Request(url, datos, h), timeout=30) as r:
        return json.load(r)


def iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def leer_fecha(s):
    return datetime.fromisoformat(re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", s.replace("Z", "+00:00")))


def frase(texto):
    """Primera frase o pregunta del texto, para el título."""
    t = (texto or "").strip().split("\n")[0].strip()
    m = re.match(r"(¿.*?\?|.*?[.!?](?=\s|$))", t)
    return (m.group(1) if m else t)[:90]


def post(titulo, publicado, visitas, url, leido=None, fuente="api"):
    return {"titulo": titulo, "publicado": iso(publicado), "visitas": int(visitas), "url": url,
            "leido": iso(leido or AHORA), "fuente": fuente}


def youtube(clave):
    b = "https://www.googleapis.com/youtube/v3/"
    ids = [i["contentDetails"]["videoId"] for i in pedir(b + "playlistItems", {
        "part": "contentDetails", "playlistId": "UU" + CANAL[2:], "maxResults": 12, "key": clave})["items"]]
    sale = []
    for v in pedir(b + "videos", {"part": "snippet,statistics,contentDetails", "id": ",".join(ids), "key": clave})["items"]:
        m = re.fullmatch(r"PT(?:(\d+)M)?(?:(\d+)S)?", v["contentDetails"]["duration"])
        if not m or int(m[1] or 0) * 60 + int(m[2] or 0) > 180:   # el episodio largo no cuenta
            continue
        sale.append(post(v["snippet"]["title"], leer_fecha(v["snippet"]["publishedAt"]),
                         v["statistics"].get("viewCount", 0), "https://www.youtube.com/shorts/" + v["id"]))
    return sale


def instagram(token):
    b = "https://graph.instagram.com/v25.0/"
    sale = []
    for m in pedir(b + "me/media", {"fields": "id,caption,permalink,timestamp,media_product_type", "limit": 6, "access_token": token})["data"]:
        if m.get("media_product_type") != "REELS" or len(sale) == 3:
            continue
        d = pedir(b + m["id"] + "/insights", {"metric": "views", "access_token": token})["data"][0]
        v = d["values"][0]["value"] if d.get("values") else d["total_value"]["value"]
        sale.append(post(frase(m.get("caption")), leer_fecha(m["timestamp"]), v, m["permalink"]))
    return sale


def tiktok(clave, secreto, renovar):
    b = "https://open.tiktokapis.com/v2/"
    t = pedir(b + "oauth/token/", formulario={"client_key": clave, "client_secret": secreto,
                                              "grant_type": "refresh_token", "refresh_token": renovar})
    if t.get("refresh_token") and t["refresh_token"] != renovar:
        print("AVISO: TikTok ha cambiado el refresh_token; habrá que renovar el secreto")
    d = pedir(b + "video/list/", {"fields": "id,title,video_description,create_time,share_url,view_count"},
              {"Authorization": "Bearer " + t["access_token"]}, {"max_count": 5})
    return [post(frase(v.get("video_description") or v.get("title")), datetime.fromtimestamp(v["create_time"], timezone.utc),
                 v.get("view_count", 0), v["share_url"].split("?")[0]) for v in d["data"]["videos"]]


def buffer(clave):
    def q(c):
        r = pedir("https://api.buffer.com", cabeceras={"Authorization": "Bearer " + clave}, cuerpo={"query": c})
        if r.get("errors"):
            raise RuntimeError("Buffer")
        return r["data"]
    org = q("query { account { organizations { id } } }")["account"]["organizations"][0]["id"]
    d = q(f'''query {{ posts(first: 30, input: {{organizationId: "{org}", filter: {{status: [sent]}}}}) {{ edges {{ node {{
        sentAt channelService text externalLink metricsUpdatedAt metrics {{ type value }} }} }} }} }}''')
    sale = {"instagram": [], "tiktok": []}
    for e in d["posts"]["edges"]:
        n = e["node"]
        if n["channelService"] in sale and n.get("sentAt") and n.get("externalLink"):
            m = {x["type"]: x["value"] for x in n.get("metrics") or []}
            if m.get("views") is not None and n.get("metricsUpdatedAt"):
                sale[n["channelService"]].append(post(frase(n["text"]), leer_fecha(n["sentAt"]), m["views"],
                                                      n["externalLink"], leer_fecha(n["metricsUpdatedAt"]), "buffer"))
    return sale


def llano(s):
    s = unicodedata.normalize("NFD", s.lower())
    return re.sub(r"[^a-z0-9 ]", "", "".join(c for c in s if not unicodedata.combining(c))).strip()


def agrupar(posts):
    """Junta el mismo vídeo en las tres redes: primero por la frase del título y, si no, por la hora más cercana del mismo día."""
    todos = sorted(((r, p) for r in REDES for p in posts.get(r, [])), key=lambda x: x[1]["publicado"])
    grupos, sueltos = [], []
    for r, p in todos:
        t = llano(p["titulo"])
        g = next((g for g in grupos if r not in g["redes"] and any(
            min(len(t), len(llano(o["titulo"]))) > 8 and (t.startswith(llano(o["titulo"])) or llano(o["titulo"]).startswith(t))
            for o in g["redes"].values()) and abs(leer_fecha(p["publicado"]) - leer_fecha(g["publicado"])) < timedelta(hours=20)), None)
        if g:
            g["redes"][r] = p
        elif r == "youtube":
            sueltos.append(p)
        else:
            grupos.append({"publicado": p["publicado"], "redes": {r: p}})
    for p in sueltos:   # en YouTube el título puede ser otro
        f = leer_fecha(p["publicado"])
        c = sorted((abs(leer_fecha(g["publicado"]) - f), i) for i, g in enumerate(grupos)
                   if "youtube" not in g["redes"] and leer_fecha(g["publicado"]).date() == f.date())
        if c and c[0][0] < timedelta(hours=3):
            grupos[c[0][1]]["redes"]["youtube"] = p
        else:
            grupos.append({"publicado": p["publicado"], "redes": {"youtube": p}})
    for g in grupos:
        y = g["redes"].get("youtube")
        g["titulo"] = (frase(y["titulo"]) if y else next(iter(g["redes"].values()))["titulo"])
    return sorted(grupos, key=lambda g: g["publicado"], reverse=True)


def main(ruta_antes, ruta_sale):
    antes = json.load(open(ruta_antes))
    viejos = {r: antes.get("posts", {}).get(r, []) for r in REDES}
    fechas = [leer_fecha(p["publicado"]) for r in REDES for p in viejos[r]]
    e = os.environ.get
    posts, bien = {}, 0
    def intenta(red, f):
        nonlocal bien
        try:
            x = f(); bien += 1; print(red, "leída:", len(x)); return x
        except Exception as err:
            print(red, "ha fallado:", type(err).__name__, getattr(err, "code", "")); return None
    if e("YOUTUBE_API_KEY"):
        posts["youtube"] = intenta("youtube", lambda: youtube(e("YOUTUBE_API_KEY")))
    if e("INSTAGRAM_TOKEN"):
        posts["instagram"] = intenta("instagram", lambda: instagram(e("INSTAGRAM_TOKEN")))
    if e("TIKTOK_REFRESH_TOKEN"):
        posts["tiktok"] = intenta("tiktok", lambda: tiktok(e("TIKTOK_CLIENT_KEY"), e("TIKTOK_CLIENT_SECRET"), e("TIKTOK_REFRESH_TOKEN")))
    if e("BUFFER_API_KEY") and not (posts.get("instagram") and posts.get("tiktok")):
        b = intenta("buffer", lambda: buffer(e("BUFFER_API_KEY"))) or {}
        for r in ("instagram", "tiktok"):
            posts[r] = posts.get(r) or b.get(r)
    if not bien:
        print("Sin claves o sin respuesta: se queda la última lectura"); return
    final = {}
    for r in REDES:
        mapa = {p["url"]: p for p in viejos[r]}
        nuevos = posts.get(r)
        if not nuevos:
            final[r] = viejos[r]; continue
        for p in nuevos:
            v = mapa.get(p["url"])
            if v and v["leido"] != p["leido"]:
                p["antes"] = {"visitas": v["visitas"], "leido": v["leido"]}
            elif v and v.get("antes"):
                p["antes"] = v["antes"]
        final[r] = sorted(nuevos, key=lambda p: p["publicado"], reverse=True)[:3]
    ultima = max(leer_fecha(p["publicado"]) for r in REDES for p in final[r])
    guardado = leer_fecha(antes["actualizado"]) if antes.get("actualizado") else None
    urls = lambda d: {p["url"] for r in REDES for p in d.get(r, [])}
    if guardado and AHORA - ultima > SEGUIDO and AHORA - guardado < timedelta(minutes=55) and urls(final) == urls(viejos):
        print("Sin subidas recientes y con lectura de hace menos de una hora"); return
    videos = [{"titulo": g["titulo"], "publicado": g["publicado"],
               "redes": {r: {k: p[k] for k in ("visitas", "url", "leido", "fuente", "antes") if k in p} for r, p in g["redes"].items()}}
              for g in agrupar(final)[:2]]
    json.dump({"actualizado": iso(AHORA), "videos": videos, "posts": final}, open(ruta_sale, "w"), ensure_ascii=False, indent=1)
    print("Guardado:", len(videos), "vídeos")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
