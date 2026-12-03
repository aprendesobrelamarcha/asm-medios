"""Genera el feed RSS del podcast «Qué hay de nuevo» a partir de qhdn/episodios.json.

Uso:  python generar_feed.py RUTA_DE_qhdn [--email correo]
Para añadir un episodio, la fábrica deja el MP3 en qhdn/episodios/ y añade una
entrada a episodios.json (titulo, descripcion, archivo, fecha ISO, duracion_s);
el script calcula el tamaño en bytes y rehace feed.xml.
"""
import json, os, sys, uuid
from datetime import datetime
from email.utils import format_datetime
from xml.sax.saxutils import escape

BASE = "https://aprendesobrelamarcha.github.io/asm-medios/qhdn"

def generar(raiz):
    conf = json.load(open(os.path.join(raiz, "programa.json"), encoding="utf-8"))
    eps_path = os.path.join(raiz, "episodios.json")
    eps = json.load(open(eps_path, encoding="utf-8")) if os.path.exists(eps_path) else []
    items = []
    for e in sorted(eps, key=lambda e: e["fecha"], reverse=True):
        mp3 = os.path.join(raiz, "episodios", e["archivo"])
        tam = os.path.getsize(mp3)
        guid = e.setdefault("guid", str(uuid.uuid4()))  # fijo para siempre
        fecha = format_datetime(datetime.fromisoformat(e["fecha"]))
        d = int(e["duracion_s"])
        items.append(f"""    <item>
      <title>{escape(e['titulo'])}</title>
      <description><![CDATA[{e['descripcion']}]]></description>
      <enclosure url="{BASE}/episodios/{e['archivo']}" length="{tam}" type="audio/mpeg"/>
      <guid isPermaLink="false">{guid}</guid>
      <pubDate>{fecha}</pubDate>
      <itunes:duration>{d//3600:02d}:{d%3600//60:02d}:{d%60:02d}</itunes:duration>
      <itunes:episodeType>{e.get('tipo', 'full')}</itunes:episodeType>
      <itunes:explicit>false</itunes:explicit>
    </item>""")
    json.dump(eps, open(eps_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    c = conf
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:podcast="https://podcastindex.org/namespace/1.0">
  <channel>
    <title>{escape(c['titulo'])}</title>
    <link>{escape(c['web'])}</link>
    <atom:link href="{BASE}/feed.xml" rel="self" type="application/rss+xml"/>
    <language>es-ES</language>
    <description><![CDATA[{c['descripcion']}]]></description>
    <itunes:summary><![CDATA[{c['descripcion']}]]></itunes:summary>
    <itunes:author>{escape(c['autor'])}</itunes:author>
    <itunes:owner><itunes:name>{escape(c['autor'])}</itunes:name><itunes:email>{escape(c['email'])}</itunes:email></itunes:owner>
    <itunes:image href="{BASE}/portada.jpg"/>
    <image><url>{BASE}/portada.jpg</url><title>{escape(c['titulo'])}</title><link>{escape(c['web'])}</link></image>
    <itunes:category text="News"><itunes:category text="Daily News"/></itunes:category>
    <itunes:explicit>false</itunes:explicit>
    <itunes:type>episodic</itunes:type>
    <copyright>© {datetime.now().year} {escape(c['autor'])}</copyright>
{chr(10).join(items)}
  </channel>
</rss>
"""
    open(os.path.join(raiz, "feed.xml"), "w", encoding="utf-8").write(xml)
    return len(items)

if __name__ == "__main__":
    raiz = sys.argv[1]
    if "--email" in sys.argv:
        p = os.path.join(raiz, "programa.json")
        c = json.load(open(p, encoding="utf-8")); c["email"] = sys.argv[sys.argv.index("--email") + 1]
        json.dump(c, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("episodios en el feed:", generar(raiz))
