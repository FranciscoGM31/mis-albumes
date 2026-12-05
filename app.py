import html
import json
import random
from urllib.parse import quote_plus
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="Mis álbumes", page_icon="🎧", layout="centered")

ARCHIVO_GIST = "escuchados.json"
ARCHIVO_LOCAL = Path("estado_local.json")   # solo se usa si no configuraste el Gist (pruebas locales)
POR_PAGINA = 20
PLACEHOLDER = (
    "data:image/svg+xml;utf8,"
    "<svg xmlns='http://www.w3.org/2000/svg' width='96' height='96'>"
    "<rect width='96' height='96' fill='%23888' fill-opacity='.25'/>"
    "<text x='48' y='62' font-size='40' text-anchor='middle'>🎵</text></svg>"
)

st.markdown(
    """
<style>
#MainMenu,footer{visibility:hidden}
.block-container{padding-top:1.5rem;padding-bottom:3rem;max-width:720px}
h1{font-size:1.7rem!important;letter-spacing:-.5px}
.cd{display:flex;gap:14px;align-items:flex-start}
.cd img{width:108px;height:108px;object-fit:cover;border-radius:12px;flex:none;background:#2a2e38;box-shadow:0 6px 16px rgba(0,0,0,.5)}
.cd .t{font-weight:800;font-size:1.05rem;line-height:1.2}
.cd .a{color:#1ED760;font-size:.9rem;margin-top:3px;font-weight:600}
.chips{margin-top:8px}
.chip{display:inline-block;padding:2px 9px;border-radius:8px;font-size:.75rem;margin:0 5px 5px 0;background:#262a33;color:#d5d9e0}
.tag{display:inline-block;padding:2px 9px;border-radius:999px;font-size:.68rem;margin:0 5px 4px 0;background:rgba(30,215,96,.14);color:#7dffa8;font-weight:600;letter-spacing:.3px}
.tag.b{background:rgba(255,193,7,.18);color:#ffd54f}
.tag.ini{background:rgba(160,120,255,.2);color:#c9b3ff}
.tag.ok{background:#1ED760;color:#04210f}
.fila{display:flex;gap:10px;align-items:center;padding:8px 4px;border-bottom:1px solid #262a33}
.fila .n{width:28px;font-weight:800;text-align:right;color:#1ED760;flex:none}
.fila img{width:52px;height:52px;border-radius:8px;object-fit:cover;flex:none;background:#2a2e38}
.fila .x{min-width:0}
.fila .x b{display:block;line-height:1.15}
.fila .x span{opacity:.7;font-size:.8rem}
.fila .v{margin-left:auto;font-weight:700;white-space:nowrap;padding-left:8px;color:#ffd54f}
</style>
""",
    unsafe_allow_html=True,
)


# ───────────────────────── Acceso opcional con clave ─────────────────────────
def _secreto(nombre):
    try:
        return st.secrets[nombre]
    except Exception:
        return None


clave = _secreto("APP_PASSWORD")
if clave and not st.session_state.get("autenticado"):
    st.title("🎧 Mis álbumes")
    intento = st.text_input("Clave", type="password")
    if intento:
        if intento == clave:
            st.session_state["autenticado"] = True
            st.rerun()
        else:
            st.error("Clave incorrecta")
    st.stop()


# ───────────────────────── Persistencia (GitHub Gist) ─────────────────────────
def _gist():
    token, gid = _secreto("GITHUB_TOKEN"), _secreto("GIST_ID")
    if token and gid:
        return gid, {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    return None


def leer_estado():
    """Devuelve la lista de ids escuchados guardada, o None si aún no hay nada."""
    g = _gist()
    try:
        if g:
            gid, h = g
            r = requests.get(f"https://api.github.com/gists/{gid}", headers=h, timeout=15)
            r.raise_for_status()
            archivo = r.json()["files"].get(ARCHIVO_GIST)
            texto = archivo["content"] if archivo else ""
        else:
            texto = ARCHIVO_LOCAL.read_text(encoding="utf-8") if ARCHIVO_LOCAL.exists() else ""
        return json.loads(texto) if texto.strip() else None
    except Exception as e:
        st.error(f"No pude leer tu progreso guardado: {e}")
        st.stop()


def guardar_estado(est):
    contenido = json.dumps({
        "escuchados": sorted(int(i) for i in est["escuchados"]),
        "quitados": sorted(int(i) for i in est["quitados"]),
        "portadas": {str(k): v for k, v in est["portadas"].items()},
        "ediciones": {str(k): v for k, v in est["ediciones"].items()},
    })
    try:
        g = _gist()
        if g:
            gid, h = g
            r = requests.patch(
                f"https://api.github.com/gists/{gid}",
                headers=h,
                json={"files": {ARCHIVO_GIST: {"content": contenido}}},
                timeout=15,
            )
            r.raise_for_status()
        else:
            ARCHIVO_LOCAL.write_text(contenido, encoding="utf-8")
    except Exception as e:
        st.toast(f"⚠️ No se pudo guardar: {e}", icon="⚠️")


@st.cache_data
def cargar_datos():
    return pd.read_csv("datos.csv", keep_default_na=False, na_values=[""]).fillna({"portada": ""})


base = cargar_datos()

if "estado" not in st.session_state:
    g = leer_estado() or {}
    st.session_state["estado"] = {
        "escuchados": set(int(i) for i in g.get("escuchados", [])),
        "quitados": set(int(i) for i in g.get("quitados", [])),
        "portadas": {int(k): v for k, v in g.get("portadas", {}).items()},
        "ediciones": {int(k): v for k, v in g.get("ediciones", {}).items()},
    }

IDS_EXCEL = set(base.loc[base["escuchado_excel"], "id"])   # los que ya dicen "Escuchado" en tu Excel


def escuchados_efectivos():
    e = st.session_state["estado"]
    return (IDS_EXCEL | e["escuchados"]) - e["quitados"]


def alternar(album_id):
    e = st.session_state["estado"]
    if album_id in escuchados_efectivos():
        e["escuchados"].discard(album_id)
        e["quitados"].add(album_id)
    else:
        e["quitados"].discard(album_id)
        e["escuchados"].add(album_id)
    guardar_estado(e)


ORIG = base.set_index("id")[["artista", "album", "anio"]].to_dict("index")   # valores originales del Excel


def guardar_correccion(album_id):
    S = st.session_state
    est = S["estado"]
    artista, album = S[f"ea{album_id}"].strip(), S[f"eb{album_id}"].strip()
    anio = int(S[f"ey{album_id}"])
    url = S.get(f"u{album_id}", "").strip()
    if not artista or not album:
        st.toast("El artista y el álbum no pueden quedar vacíos", icon="⚠️")
        return
    if url and not url.lower().startswith("http"):
        st.toast("El link de la portada debe empezar con http", icon="⚠️")
        return
    nuevo = {"artista": artista, "album": album, "anio": anio}
    if nuevo == ORIG[album_id]:
        est["ediciones"].pop(album_id, None)
    else:
        est["ediciones"][album_id] = nuevo
    if url:
        est["portadas"][album_id] = url
    else:
        est["portadas"].pop(album_id, None)
    S.pop("f_anio", None)   # por si el rango de años cambió
    guardar_estado(est)
    st.toast("Guardado", icon="✅")


def quitar_portada(album_id):
    st.session_state["estado"]["portadas"].pop(album_id, None)
    st.session_state[f"u{album_id}"] = ""
    guardar_estado(st.session_state["estado"])


def restaurar_original(album_id):
    S = st.session_state
    S["estado"]["ediciones"].pop(album_id, None)
    o = ORIG[album_id]
    S[f"ea{album_id}"], S[f"eb{album_id}"], S[f"ey{album_id}"] = o["artista"], o["album"], int(o["anio"])
    S.pop("f_anio", None)
    guardar_estado(S["estado"])


# ───────────────────────── Datos derivados ─────────────────────────
df = base.copy()
for _i, _e in st.session_state["estado"]["ediciones"].items():
    for _c, _v in _e.items():
        df.loc[df["id"] == _i, _c] = _v
df["anio"] = df["anio"].astype(int)
df["editado"] = df["id"].isin(st.session_state["estado"]["ediciones"].keys())
df["escuchado"] = df["id"].isin(escuchados_efectivos())
_man = st.session_state["estado"]["portadas"]
df["portada_manual"] = df["id"].isin(_man.keys())
df["portada"] = [_man.get(i) or p for i, p in zip(df["id"], df["portada"])]
con_escuchado = set(df.loc[df["escuchado"], "artista"])
df["iniciado"] = (df["artista_iniciado"] == "INICIADO") | df["artista"].isin(con_escuchado)

total, hechos = len(df), int(df["escuchado"].sum())
min_total, min_hechos = df["minutos"].sum(), df.loc[df["escuchado"], "minutos"].sum()

st.title("🎧 Mis álbumes")
st.progress(hechos / total, text=f"{hechos} de {total} álbumes ({hechos / total:.1%})")

# ───────────────────────── Filtros ─────────────────────────
DEFAULTS = {
    "f_texto": "",
    "f_estado": "Por escuchar",
    "f_genero": [],
    "f_decada": [],
    "f_idioma": [],
    "f_rango": [],
    "f_artista": [],
    "f_bold_alb": "Todos",
    "f_bold_art": "Todos",
    "f_inic": "Todos",
    "f_anio": (int(df["anio"].min()), int(df["anio"].max())),
    "f_rating": (float(df["rating"].min()), float(df["rating"].max())),
    "f_min": (int(df["minutos"].min()), int(df["minutos"].max())),
    "f_nr": 0,
}


def limpiar_filtros():
    for k in DEFAULTS:
        st.session_state.pop(k, None)


def opciones(col):
    return sorted(df[col].dropna().unique())


with st.expander("🔎 Filtros y orden", expanded=False):
    st.text_input("Buscar artista o álbum", key="f_texto")
    st.radio("Estado", ["Por escuchar", "Escuchados", "Todos"], key="f_estado", horizontal=True)
    st.multiselect("Género", opciones("genero"), key="f_genero")
    st.multiselect("Década", opciones("decada"), key="f_decada")
    st.multiselect("Idioma", opciones("idioma"), key="f_idioma")
    st.multiselect("Duración (rango)", ["Compacto", "Regular", "Intermedio", "Prolongado", "Extenso", "Evolucionado", "Monumental"], key="f_rango")
    st.multiselect("Artista", opciones("artista"), key="f_artista")
    st.selectbox("Álbum bolded", ["Todos", "Solo BOLDED", "Solo NORMAL"], key="f_bold_alb")
    st.selectbox("Artista bolded", ["Todos", "Solo BOLDED", "Solo NORMAL"], key="f_bold_art")
    st.selectbox("Artista iniciado", ["Todos", "Solo iniciados", "Solo no iniciados"], key="f_inic")
    st.slider("Año", *DEFAULTS["f_anio"], value=DEFAULTS["f_anio"], key="f_anio")
    st.slider("Rating", *DEFAULTS["f_rating"], value=DEFAULTS["f_rating"], step=0.01, key="f_rating")
    st.slider("Minutos", *DEFAULTS["f_min"], value=DEFAULTS["f_min"], key="f_min")
    st.number_input("Mínimo de ratings", min_value=0, step=500, key="f_nr")
    st.divider()
    ORDENES = {
        "Rating": "rating",
        "Nº de ratings": "num_ratings",
        "Año": "anio",
        "Minutos": "minutos",
        "Artista": "artista",
        "Álbum": "album",
        "Posición original": "id",
        "🎲 Aleatorio": None,
    }
    st.selectbox("Ordenar por", list(ORDENES), key="o_campo")
    st.radio("Dirección", ["Descendente", "Ascendente"], key="o_dir", horizontal=True)
    if st.session_state.get("o_campo") == "🎲 Aleatorio":
        if st.button("🎲 Mezclar de nuevo"):
            st.session_state["semilla"] = random.randint(0, 10**9)
    st.button("Limpiar filtros", on_click=limpiar_filtros)

S = st.session_state


def v(k):
    return S.get(k, DEFAULTS.get(k))


def mascara(ignorar_estado=False):
    mk = pd.Series(True, index=df.index)
    if v("f_texto").strip():
        t = v("f_texto").strip().lower()
        mk &= df["artista"].str.lower().str.contains(t, regex=False) | df["album"].str.lower().str.contains(t, regex=False)
    if not ignorar_estado:
        if v("f_estado") == "Por escuchar":
            mk &= ~df["escuchado"]
        elif v("f_estado") == "Escuchados":
            mk &= df["escuchado"]
    for clave_f, col in [("f_genero", "genero"), ("f_decada", "decada"), ("f_idioma", "idioma"), ("f_rango", "rango"), ("f_artista", "artista")]:
        if v(clave_f):
            mk &= df[col].isin(v(clave_f))
    if v("f_bold_alb") != "Todos":
        mk &= df["bolded_album"] == ("BOLDED" if "BOLDED" in v("f_bold_alb") else "NORMAL")
    if v("f_bold_art") != "Todos":
        mk &= df["bolded_artista"] == ("BOLDED" if "BOLDED" in v("f_bold_art") else "NORMAL")
    if v("f_inic") != "Todos":
        mk &= df["iniciado"] == (v("f_inic") == "Solo iniciados")
    a0, a1 = v("f_anio"); r0, r1 = v("f_rating"); n0, n1 = v("f_min")
    mk &= df["anio"].between(a0, a1) & df["rating"].between(r0, r1) & df["minutos"].between(n0, n1)
    mk &= df["num_ratings"] >= v("f_nr")
    return mk


m = mascara()
f = df[m]

campo, ascendente = ORDENES[S.get("o_campo", "Rating")], S.get("o_dir", "Descendente") == "Ascendente"
if campo is None:
    f = f.sample(frac=1, random_state=S.get("semilla", 1))
else:
    f = f.sort_values([campo, "id"], ascending=[ascendente, True], kind="stable")


# ───────────────────────── Piezas de UI ─────────────────────────
def esc(x):
    return html.escape(str(x)).replace("$", "&#36;")


def img(url):
    return f'<img src="{esc(url) if url else PLACEHOLDER}" loading="lazy" referrerpolicy="no-referrer" alt="">'


def tarjeta(r):
    chips = (f'<span class="chip">⭐ {r.rating:.2f}</span><span class="chip">👥 {r.num_ratings:,}</span>'
             f'<span class="chip">⏱ {r.minutos} min</span>')
    tags = f'<span class="tag">{esc(r.genero)}</span><span class="tag">{esc(r.idioma)}</span><span class="tag">{esc(r.rango)}</span>'
    if r.bolded_album == "BOLDED":
        tags += '<span class="tag b">★ BOLDED</span>'
    if r.iniciado:
        tags += '<span class="tag ini">🎤 ARTISTA INICIADO</span>'
    if r.escuchado:
        tags += '<span class="tag ok">✓ ESCUCHADO</span>'
    st.markdown(
        f'<div class="cd">{img(r.portada)}<div>'
        f'<div class="t">{esc(r.album)}</div>'
        f'<div class="a">{esc(r.artista)} · {r.anio}</div>'
        f'<div class="chips">{chips}</div><div>{tags}</div></div></div>',
        unsafe_allow_html=True,
    )


def fila(n, url, titulo, sub, valor):
    st.markdown(
        f'<div class="fila"><div class="n">{n}</div>{img(url)}'
        f'<div class="x"><b>{esc(titulo)}</b><span>{esc(sub)}</span></div>'
        f'<div class="v">{esc(valor)}</div></div>',
        unsafe_allow_html=True,
    )


tab_lista, tab_tops, tab_prog, tab_port = st.tabs(["📋 Lista", "🏆 Tops", "📊 Progreso", "🛠️ Corregir"])

# ───────────────────────── Lista ─────────────────────────
with tab_lista:
    firma = (len(f), tuple(f["id"].head(5)), S.get("o_campo"), S.get("o_dir"))
    if S.get("_firma") != firma:
        S["_firma"], S["pagina"] = firma, 1
    paginas = max(1, -(-len(f) // POR_PAGINA))
    S["pagina"] = min(S.get("pagina", 1), paginas)

    def ir(delta):
        S["pagina"] = min(max(1, S["pagina"] + delta), paginas)

    def nav(sufijo):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.button("◀", key=f"prev{sufijo}", on_click=ir, args=(-1,), disabled=S["pagina"] <= 1)
            st.markdown(f"**Pág. {S['pagina']} / {paginas}** · {len(f)} álbumes")
            st.button("▶", key=f"next{sufijo}", on_click=ir, args=(1,), disabled=S["pagina"] >= paginas)

    if f.empty:
        st.info("Ningún álbum cumple esos filtros.")
    else:
        nav("_top")
        ini = (S["pagina"] - 1) * POR_PAGINA
        for r in f.iloc[ini : ini + POR_PAGINA].itertuples():
            with st.container(border=True):
                tarjeta(r)
                st.button(
                    "↩️ Quitar de escuchados" if r.escuchado else "✅ Marcar como escuchado",
                    key=f"b{r.id}",
                    on_click=alternar,
                    args=(r.id,),
                    type="secondary" if r.escuchado else "primary",
                    width="stretch",
                )
        nav("_bot")

# ───────────────────────── Tops ─────────────────────────
with tab_tops:
    st.caption("Los tops respetan los filtros de arriba (por defecto: solo lo que te falta por escuchar).")
    tipo = st.radio("Top de", ["Álbumes", "Artistas"], horizontal=True)
    n = st.slider("Cantidad", 5, 50, 10, step=5)
    if f.empty:
        st.info("Ningún álbum cumple esos filtros.")
    elif tipo == "Álbumes":
        METRICAS = {
            "Mejor rating": ("rating", False, lambda r: f"⭐ {r.rating:.2f}"),
            "Más ratings (más populares)": ("num_ratings", False, lambda r: f"{r.num_ratings:,}"),
            "Más cortos": ("minutos", True, lambda r: f"{r.minutos} min"),
            "Más largos": ("minutos", False, lambda r: f"{r.minutos} min"),
            "Más antiguos": ("anio", True, lambda r: str(r.anio)),
            "Más recientes": ("anio", False, lambda r: str(r.anio)),
        }
        met = st.selectbox("Métrica", list(METRICAS))
        col, asc, fmt = METRICAS[met]
        top = f.sort_values([col, "rating"], ascending=[asc, False]).head(n)
        for i, r in enumerate(top.itertuples(), 1):
            fila(i, r.portada, r.album, f"{r.artista} · {r.anio}" + (" · ✅" if r.escuchado else ""), fmt(r))
    else:
        g = f.groupby("artista").agg(
            albumes=("id", "count"),
            rating=("rating", "mean"),
            ratings=("num_ratings", "sum"),
            escuchados=("escuchado", "sum"),
            portada_idx=("rating", "idxmax"),
        )
        g["portada"] = f.loc[g["portada_idx"], "portada"].values
        METRICAS_A = {
            "Más álbumes": ("albumes", lambda r: f"{r.albumes} álb."),
            "Mejor rating promedio (mín. 2 álbumes)": ("rating", lambda r: f"⭐ {r.rating:.2f}"),
            "Más ratings en total": ("ratings", lambda r: f"{int(r.ratings):,}"),
            "Más álbumes escuchados": ("escuchados", lambda r: f"{int(r.escuchados)} ✅"),
        }
        met = st.selectbox("Métrica", list(METRICAS_A))
        col, fmt = METRICAS_A[met]
        if col == "rating":
            g = g[g["albumes"] >= 2]
        top = g.sort_values([col, "albumes"], ascending=False).head(n)
        for i, r in enumerate(top.reset_index().itertuples(), 1):
            fila(i, r.portada, r.artista, f"{r.albumes} álbumes en la selección", fmt(r))

# ───────────────────────── Progreso ─────────────────────────
with tab_prog:
    usar_filtros = st.toggle("Calcular solo sobre lo filtrado", value=False)
    if usar_filtros:
        st.caption("Se aplican los filtros, salvo el de Estado (si no, el avance siempre saldría 0% o 100%).")
    p = df[mascara(ignorar_estado=True)] if usar_filtros else df
    pt, ph = len(p), int(p["escuchado"].sum())
    mt, mh = p["minutos"].sum(), p.loc[p["escuchado"], "minutos"].sum()
    if pt == 0:
        st.info("No hay álbumes con esos filtros.")
    else:
        st.progress(ph / pt, text=f"Álbumes: {ph} / {pt} ({ph / pt:.1%})")
        st.progress(mh / mt if mt else 0, text=f"Tiempo: {mh / 60:.1f} h / {mt / 60:.1f} h ({(mh / mt if mt else 0):.1%})")
        with st.container(horizontal=True):
            st.metric("Escuchados", ph)
            st.metric("Por escuchar", pt - ph)
            st.metric("Horas por escuchar", f"{(mt - mh) / 60:.0f}")
        st.metric("Artistas iniciados", f"{int(p.loc[p['iniciado'], 'artista'].nunique())} de {p['artista'].nunique()}")

        dim = st.selectbox(
            "Ver avance por…",
            {"Género": "genero", "Década": "decada", "Idioma": "idioma", "Duración (rango)": "rango", "Álbum bolded": "bolded_album", "Artista bolded": "bolded_artista"}.keys(),
        )
        col = {"Género": "genero", "Década": "decada", "Idioma": "idioma", "Duración (rango)": "rango", "Álbum bolded": "bolded_album", "Artista bolded": "bolded_artista"}[dim]
        t = p.groupby(col).agg(Total=("id", "count"), Escuchados=("escuchado", "sum")).reset_index()
        t["Avance"] = (t["Escuchados"] / t["Total"] * 100).round(1)
        st.dataframe(
            t.sort_values("Total", ascending=False).rename(columns={col: dim}),
            hide_index=True,
            width="stretch",
            column_config={"Avance": st.column_config.ProgressColumn("Avance", format="%.1f%%", min_value=0, max_value=100)},
        )

    st.divider()
    lista = df.loc[df["escuchado"], ["artista", "album", "anio", "rating"]].sort_values(["artista", "anio"])
    st.download_button("⬇️ Respaldo de escuchados (CSV)", lista.to_csv(index=False).encode("utf-8"), "escuchados.csv", "text/csv")


# ───────────────────────── Corregir (portada, artista, álbum, año) ─────────────────────────
with tab_port:
    sin = df[df["portada"] == ""]
    st.markdown(
        f"**{len(sin)}** álbumes sin portada de {len(df)} · {int(df['portada_manual'].sum())} portadas puestas a mano · "
        f"{int(df['editado'].sum())} álbumes con datos corregidos"
    )
    st.caption("Aquí puedes cambiar el artista, el álbum, el año y la portada. Para la portada: busca la imagen, copia su dirección "
               "(en el celular, mantén presionada la imagen → «Copiar dirección de la imagen») y pégala abajo.")
    modo = st.radio("Mostrar", ["Solo sin portada", "Todos"], horizontal=True, key="p_modo")
    q = st.text_input("Buscar artista o álbum", key="p_q")
    lp = sin if modo.startswith("Solo") else df
    if q.strip():
        t = q.strip().lower()
        lp = lp[lp["artista"].str.lower().str.contains(t, regex=False) | lp["album"].str.lower().str.contains(t, regex=False)]
    lp = lp.sort_values(["artista", "anio", "id"])
    PP = 10
    paginas_p = max(1, -(-len(lp) // PP))
    pag = st.number_input("Página", 1, paginas_p, 1, key="p_pag") if paginas_p > 1 else 1
    for r in lp.iloc[(pag - 1) * PP : pag * PP].itertuples():
        with st.container(border=True):
            st.markdown(
                f'<div class="cd">{img(r.portada)}<div><div class="t">{esc(r.album)}</div>'
                f'<div class="a">{esc(r.artista)} · {r.anio}</div></div></div>',
                unsafe_allow_html=True,
            )
            if r.editado:
                o = ORIG[r.id]
                st.caption(f"Original en el Excel: {o['artista']} — {o['album']} ({o['anio']})")
            for k, valor in (("ea", r.artista), ("eb", r.album), ("ey", int(r.anio))):
                if f"{k}{r.id}" not in st.session_state:
                    st.session_state[f"{k}{r.id}"] = valor
            st.text_input("Artista", key=f"ea{r.id}")
            st.text_input("Álbum", key=f"eb{r.id}")
            st.number_input("Año", min_value=1000, max_value=2100, step=1, key=f"ey{r.id}")
            st.link_button(
                "🔍 Buscar portada en Google",
                "https://www.google.com/search?tbm=isch&q=" + quote_plus(f"{r.artista} {r.album} album cover"),
            )
            if f"u{r.id}" not in st.session_state:
                st.session_state[f"u{r.id}"] = _man.get(r.id, "")
            st.text_input("Link de la imagen (portada)", key=f"u{r.id}", placeholder="https://…")
            with st.container(horizontal=True):
                st.button("💾 Guardar", key=f"g{r.id}", on_click=guardar_correccion, args=(r.id,), type="primary")
                if r.portada_manual:
                    st.button("🗑️ Quitar mi portada", key=f"q{r.id}", on_click=quitar_portada, args=(r.id,))
                if r.editado:
                    st.button("↩️ Restaurar datos originales", key=f"r{r.id}", on_click=restaurar_original, args=(r.id,))
    st.divider()
    st.download_button("⬇️ Lista de álbumes sin portada (CSV)", sin[["id", "artista", "album", "anio"]].to_csv(index=False).encode("utf-8"), "sin_portada.csv", "text/csv")
