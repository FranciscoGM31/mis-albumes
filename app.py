import hmac
import re
import time
import html
import io
import json
import unicodedata
from difflib import SequenceMatcher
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
 .gr{display:grid}
.mk{position:absolute;top:4px;right:4px;display:flex;gap:3px;z-index:1}
.mk span{border-radius:999px;font-size:.72rem;font-weight:800;padding:0 6px;line-height:1.35}
.mk .okc{background:#1ED760;color:#04210f}
.mk .fvt{background:#ffd54f;color:#3a2a00}
.gi.fav{box-shadow:0 0 14px 3px rgba(255,213,79,.75);filter:brightness(1.12) saturate(1.08)}
[class*="st-key-igc_"]{position:relative;gap:0!important}
[class*="st-key-igc_"] [data-testid="stElementContainer"]{margin:0!important}
[class*="st-key-igb_"]{position:absolute!important;inset:0;z-index:3;width:100%!important;height:100%!important}
[class*="st-key-igb_"] [data-testid="stButton"],[class*="st-key-igb_"] button{width:100%!important;height:100%!important;opacity:0;min-height:0!important}
.gra{display:grid}
.grm{display:grid}
.gi{position:relative;aspect-ratio:1/1;overflow:hidden;border-radius:0;background:#2a2e38}
.gi img{width:100%;height:100%;object-fit:cover;display:block}
.gi .ph{width:100%;height:100%;display:flex;align-items:center;justify-content:center;font-size:2rem;opacity:.5}
.gi .ck{position:absolute;top:4px;right:4px;background:#1ED760;color:#04210f;border-radius:999px;font-size:.7rem;font-weight:800;padding:0 6px}
.gi .nm{position:absolute;left:0;right:0;bottom:0;padding:16px 5px 4px;background:linear-gradient(transparent,rgba(0,0,0,.88));font-size:.65rem;line-height:1.15;color:#fff;font-weight:600}
.gi .nm small{font-weight:400;opacity:.8}
.pin{text-align:center;font-size:2rem;letter-spacing:.5rem;min-height:3rem;margin:.4rem 0}
[class*="st-key-kp_"] button{height:3.6rem;font-size:1.5rem;font-weight:700}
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


CLAVE_ELIM = _secreto("CLAVE_ELIMINAR") or _secreto("APP_PASSWORD")
clave = _secreto("APP_PASSWORD")


@st.cache_resource
def _control_intentos():
    return {"fallos": 0, "bloqueado_hasta": 0.0}       # compartido entre todas las sesiones


def verificar_pin(intento, secreto):
    """(ok, mensaje). Tras 5 fallos seguidos bloquea 5 minutos para todos (frena adivinar claves numéricas)."""
    c, ahora = _control_intentos(), time.time()
    if ahora < c["bloqueado_hasta"]:
        return False, f"Demasiados intentos fallidos. Espera unos {int((c['bloqueado_hasta'] - ahora) // 60) + 1} min."
    if hmac.compare_digest(str(intento), str(secreto)):
        c["fallos"] = 0
        return True, ""
    c["fallos"] += 1
    if c["fallos"] >= 5:
        c["fallos"], c["bloqueado_hasta"] = 0, ahora + 300
        return False, "Clave incorrecta. Bloqueado 5 minutos."
    return False, f"Clave incorrecta ({5 - c['fallos']} intentos restantes)."


def teclado_pin(pref):
    """Teclado numérico en pantalla (no abre el teclado del celular). Devuelve el PIN al pulsar OK; si no, None."""
    S = st.session_state
    k = f"pin_{pref}"
    S.setdefault(k, "")

    def add(d):
        if len(S[k]) < 12:
            S[k] += d

    def borrar():
        S[k] = S[k][:-1]

    n = len(S[k])
    puntos = " ".join(["●"] * n + ["○"] * max(0, 4 - n))
    st.markdown(f'<div class="pin">{puntos}</div>', unsafe_allow_html=True)
    for fila_t in (("1", "2", "3"), ("4", "5", "6"), ("7", "8", "9")):
        with st.container(horizontal=True):
            for d in fila_t:
                st.button(d, key=f"kp_{pref}_{d}", on_click=add, args=(d,), width="stretch")
    with st.container(horizontal=True):
        st.button("⌫", key=f"kp_{pref}_del", on_click=borrar, width="stretch")
        st.button("0", key=f"kp_{pref}_0", on_click=add, args=("0",), width="stretch")
        ok = st.button("OK", key=f"kp_{pref}_ok", type="primary", width="stretch")
    if ok:
        pin, S[k] = S[k], ""
        return pin
    return None


def pedir_clave(pref, secreto):
    """Teclado numérico si la clave son solo dígitos; si tiene letras, caja de texto normal (para no dejarte fuera)."""
    if str(secreto).isdigit():
        return teclado_pin(pref)
    txt = st.text_input("Clave", type="password", key=f"txt_{pref}")
    if st.button("Entrar", key=f"txtok_{pref}", type="primary") and txt:
        return txt
    return None


if clave and not st.session_state.get("autenticado"):
    st.title("🎧 Mis álbumes")
    st.caption("Ingresa tu clave")
    _intento = pedir_clave("login", clave)
    if _intento is not None:
        _ok, _msg = verificar_pin(_intento, clave)
        if _ok:
            st.session_state["autenticado"] = True
            st.rerun()
        st.error(_msg)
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
            if archivo and archivo.get("truncated"):
                texto = requests.get(archivo["raw_url"], headers=h, timeout=20).text
        else:
            texto = ARCHIVO_LOCAL.read_text(encoding="utf-8") if ARCHIVO_LOCAL.exists() else ""
        return json.loads(texto) if texto.strip() else None
    except Exception as e:
        st.error(f"No pude leer tu progreso guardado: {e}")
        st.stop()


def serializar(est):
    return json.dumps(separators=(",", ":"), ensure_ascii=False, obj={
        "escuchados": sorted(int(i) for i in est["escuchados"]),
        "quitados": sorted(int(i) for i in est["quitados"]),
        "portadas": {str(k): v for k, v in est["portadas"].items()},
        "ediciones": {str(k): v for k, v in est["ediciones"].items()},
        "eliminados": sorted(int(i) for i in est["eliminados"]),
        "favoritos": sorted(int(i) for i in est["favoritos"]),
        "agregados": {str(k): v for k, v in est["agregados"].items()},
        "listas": est["listas"],
    })


def _escribir(contenido):
    """Escribe en el Gist (o en un archivo local). Devuelve (ok, mensaje_de_error)."""
    g = _gist()
    if not g:
        ARCHIVO_LOCAL.write_text(contenido, encoding="utf-8")
        return True, ""
    gid, h = g
    r = None
    for intento in range(3):
        try:
            r = requests.patch(
                f"https://api.github.com/gists/{gid}",
                headers=h,
                json={"files": {ARCHIVO_GIST: {"content": contenido}}},
                timeout=20,
            )
        except requests.RequestException as e:
            return False, f"sin conexión con GitHub ({e.__class__.__name__})"
        if r.status_code in (403, 429) and intento < 2:   # límite temporal: espera y reintenta
            try:
                espera = min(int(r.headers.get("Retry-After", 3)), 8)
            except ValueError:
                espera = 3
            time.sleep(espera)
            continue
        break
    if r.ok:
        return True, ""
    try:
        msg = r.json().get("message", "")
    except Exception:
        msg = r.text[:150]
    return False, f"{r.status_code}: {msg}"


def guardar_estado(est):
    S = st.session_state
    contenido = serializar(est)
    if S.get("_ultimo_guardado") == contenido and not S.get("_pendiente"):
        S["_sucio"] = False
        return True
    ok, err = _escribir(contenido)
    S["_pendiente"] = not ok
    S["_error_guardado"] = err
    if ok:
        S["_ultimo_guardado"] = contenido
        S["_sucio"], S["_ult_guardado_t"] = False, time.time()
    else:
        st.toast(f"⚠️ No se pudo guardar en GitHub — {err}", icon="⚠️")
    return ok


def reintentar_guardado():
    guardar_estado(st.session_state["estado"])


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
        "eliminados": set(int(i) for i in g.get("eliminados", [])),
        "favoritos": set(int(i) for i in g.get("favoritos", [])),
        "agregados": {int(k): v for k, v in g.get("agregados", {}).items()},
        "listas": g.get("listas", {}),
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
        e["favoritos"].discard(album_id)          # solo los escuchados pueden ser favoritos
    else:
        e["quitados"].discard(album_id)
        e["escuchados"].add(album_id)
    guardar_estado(e)


def alternar_fav(album_id):
    """Marca/quita favorito (solo álbumes escuchados). Guarda en GitHub como mucho cada ~10 s para no chocar con su límite."""
    S = st.session_state
    if album_id not in escuchados_efectivos():
        return
    S["estado"]["favoritos"].symmetric_difference_update({album_id})
    S["_sucio"] = True
    if time.time() - S.get("_ult_guardado_t", 0) > 10:
        guardar_estado(S["estado"])


def guardar_ahora():
    guardar_estado(st.session_state["estado"])


def aplicar_favoritos_multi(ids_validos):
    S = st.session_state
    S["estado"]["favoritos"] = set(S.get("m_favsel", [])) & set(ids_validos)
    guardar_estado(S["estado"])


ORIG_BASE = base.set_index("id")[["artista", "album", "anio", "idioma"]].to_dict("index")   # valores originales del Excel


def original(album_id):
    ag = st.session_state["estado"]["agregados"]
    if album_id in ag:
        r = ag[album_id]
        return {"artista": r["artista"], "album": r["album"], "anio": int(r["anio"]), "idioma": r.get("idioma", "")}
    return ORIG_BASE[album_id]


def decada_de(anio):
    d = int(anio) // 10 * 10
    return f"{d}-{d + 9}"


def rango_de(minutos):
    for tope, nombre in [(29, "Compacto"), (40, "Intermedio"), (50, "Regular"), (60, "Extenso"), (80, "Prolongado"), (120, "Evolucionado")]:
        if minutos <= tope:
            return nombre
    return "Monumental"


@st.dialog("🔒 Confirma con tu clave")
def dialogo_eliminar(album_id, titulo):
    S = st.session_state
    st.write(f"Vas a eliminar **{titulo}**. Podrás recuperarlo desde la Papelera.")
    intento = pedir_clave(f"del{album_id}", CLAVE_ELIM)
    if intento is not None:
        ok, msg = verificar_pin(intento, CLAVE_ELIM)
        if ok:
            S["estado"]["eliminados"].add(album_id)
            guardar_estado(S["estado"])
            S["_toast"] = "Álbum eliminado (puedes recuperarlo en la Papelera)"
            st.rerun()
        else:
            st.error(msg)


def restaurar_eliminado(album_id):
    st.session_state["estado"]["eliminados"].discard(album_id)
    guardar_estado(st.session_state["estado"])


def guardar_correccion(album_id):
    S = st.session_state
    est = S["estado"]
    artista, album = S[f"ea{album_id}"].strip(), S[f"eb{album_id}"].strip()
    anio = int(S[f"ey{album_id}"])
    idioma = str(S.get(f"ei{album_id}") or "").strip() or original(album_id)["idioma"]
    url = S.get(f"u{album_id}", "").strip()
    if not artista or not album:
        st.toast("El artista y el álbum no pueden quedar vacíos", icon="⚠️")
        return
    if url and not url.lower().startswith("http"):
        st.toast("El link de la portada debe empezar con http", icon="⚠️")
        return
    nuevo = {"artista": artista, "album": album, "anio": anio, "idioma": idioma}
    if nuevo == original(album_id):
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
    o = original(album_id)
    S[f"ea{album_id}"], S[f"eb{album_id}"], S[f"ey{album_id}"] = o["artista"], o["album"], int(o["anio"])
    S[f"ei{album_id}"] = o["idioma"]
    S.pop("f_anio", None)
    guardar_estado(S["estado"])


# ───────────────────────── Datos derivados ─────────────────────────
_est = st.session_state["estado"]
if _est["agregados"]:
    todos = pd.concat([base, pd.DataFrame(list(_est["agregados"].values()))], ignore_index=True)
else:
    todos = base.copy()
for _i, _e in _est["ediciones"].items():
    for _c, _v in _e.items():
        todos.loc[todos["id"] == _i, _c] = _v
todos["anio"] = todos["anio"].astype(int)
todos["minutos"] = todos["minutos"].astype(int)
todos["num_ratings"] = todos["num_ratings"].astype(int)
todos["rating"] = todos["rating"].astype(float)
_ed = todos["id"].isin(_est["ediciones"].keys())
todos.loc[_ed, "decada"] = todos.loc[_ed, "anio"].map(decada_de)
todos["editado"] = _ed
todos["escuchado"] = todos["id"].isin(escuchados_efectivos())
todos["fav"] = todos["id"].isin(_est["favoritos"]) & todos["escuchado"]
_man = _est["portadas"]
todos["portada_manual"] = todos["id"].isin(_man.keys())
todos["portada"] = [_man.get(i) or p for i, p in zip(todos["id"], todos["portada"])]
_el = todos["id"].isin(_est["eliminados"])
papelera = todos[_el]
df = todos[~_el].copy()
con_escuchado = set(df.loc[df["escuchado"], "artista"])
df["iniciado"] = (df["artista_iniciado"] == "INICIADO") | df["artista"].isin(con_escuchado)

total, hechos = len(df), int(df["escuchado"].sum())
min_total, min_hechos = df["minutos"].sum(), df.loc[df["escuchado"], "minutos"].sum()

if st.session_state.get("_sucio") and time.time() - st.session_state.get("_ult_guardado_t", 0) > 10:
    guardar_estado(st.session_state["estado"])
st.title("🎧 Mis álbumes")
if st.session_state.get("_toast"):
    st.toast(st.session_state.pop("_toast"), icon="🗑️")
st.progress(hechos / total, text=f"{hechos} de {total} álbumes ({hechos / total:.1%})")
if st.session_state.get("_pendiente"):
    st.warning(
        "⚠️ Tus últimos cambios todavía NO están guardados en GitHub "
        f"({st.session_state.get('_error_guardado', '')}). Siguen en esta pantalla: no cierres ni recargues la página. "
        "Espera uno o dos minutos y pulsa «Reintentar»."
    )
    st.button("🔄 Reintentar guardado", on_click=reintentar_guardado, type="primary")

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


_R = ["Compacto", "Intermedio", "Regular", "Extenso", "Prolongado", "Evolucionado", "Monumental"]
RANGOS = _R + [x for x in sorted(df["rango"].dropna().unique()) if x not in _R]


def guardar_lista():
    S = st.session_state
    nombre = S.get("lista_nombre", "").strip()
    if not nombre:
        st.toast("Ponle un nombre a la lista", icon="⚠️")
        return
    filtros = {}
    for k, d in DEFAULTS.items():
        if k == "f_estado":
            continue
        val = S.get(k, d)
        if isinstance(val, (list, tuple)):
            val, d = list(val), list(d)
        if val != d:
            filtros[k] = val
    if not filtros:
        st.toast("Primero elige algún filtro", icon="⚠️")
        return
    S["estado"]["listas"][nombre] = {
        "descripcion": S.get("lista_desc", "").strip(),
        "filtros": filtros,
        "orden": [S.get("o_campo", "Rating"), S.get("o_dir", "Descendente")],
    }
    guardar_estado(S["estado"])
    S["lista_nombre"], S["lista_desc"] = "", ""
    st.toast(f"Lista «{nombre}» guardada", icon="📚")


def eliminar_lista(nombre):
    st.session_state["estado"]["listas"].pop(nombre, None)
    guardar_estado(st.session_state["estado"])


def cargar_lista_en_panel(nombre):
    S = st.session_state
    L = S["estado"]["listas"][nombre]
    limpiar_filtros()
    for k, val in L["filtros"].items():
        S[k] = tuple(val) if k in ("f_anio", "f_rating", "f_min") else val
    S["o_campo"], S["o_dir"] = L.get("orden", ["Rating", "Descendente"])
    st.toast("Filtros cargados. Ve a la pestaña 📋 Lista", icon="🎛️")


with st.expander("🔎 Filtros y orden", expanded=False):
    st.text_input("Buscar artista o álbum", key="f_texto")
    st.radio("Estado", ["Por escuchar", "Escuchados", "Todos"], key="f_estado", horizontal=True)
    st.multiselect("Género", opciones("genero"), key="f_genero")
    st.multiselect("Década", opciones("decada"), key="f_decada")
    st.multiselect("Idioma", opciones("idioma"), key="f_idioma")
    st.multiselect("Duración (rango)", RANGOS, key="f_rango")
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
    st.divider()
    st.markdown("**📚 Guardar estos filtros como lista**")
    st.text_input("Nombre de la lista", key="lista_nombre")
    st.text_area("Descripción (opcional)", key="lista_desc", height=70)
    st.button("💾 Guardar como lista", on_click=guardar_lista)
    st.caption("La lista se actualiza sola: si agregas álbumes que cumplan estos filtros, aparecen en ella.")

S = st.session_state


def v(k):
    return S.get(k, DEFAULTS.get(k))


def mascara(g=None, ignorar_estado=False):
    g = g or v
    mk = pd.Series(True, index=df.index)
    if g("f_texto").strip():
        t = g("f_texto").strip().lower()
        mk &= df["artista"].str.lower().str.contains(t, regex=False) | df["album"].str.lower().str.contains(t, regex=False)
    if not ignorar_estado:
        if g("f_estado") == "Por escuchar":
            mk &= ~df["escuchado"]
        elif g("f_estado") == "Escuchados":
            mk &= df["escuchado"]
    for clave_f, col in [("f_genero", "genero"), ("f_decada", "decada"), ("f_idioma", "idioma"), ("f_rango", "rango"), ("f_artista", "artista")]:
        if g(clave_f):
            mk &= df[col].isin(g(clave_f))
    if g("f_bold_alb") != "Todos":
        mk &= df["bolded_album"] == ("BOLDED" if "BOLDED" in g("f_bold_alb") else "NORMAL")
    if g("f_bold_art") != "Todos":
        mk &= df["bolded_artista"] == ("BOLDED" if "BOLDED" in g("f_bold_art") else "NORMAL")
    if g("f_inic") != "Todos":
        mk &= df["iniciado"] == (g("f_inic") == "Solo iniciados")
    a0, a1 = g("f_anio"); r0, r1 = g("f_rating"); n0, n1 = g("f_min")
    mk &= df["anio"].between(a0, a1) & df["rating"].between(r0, r1) & df["minutos"].between(n0, n1)
    mk &= df["num_ratings"] >= g("f_nr")
    return mk


m = mascara()
f = df[m]

def ordenar(frame, etiqueta, direccion):
    campo = ORDENES.get(etiqueta, "rating")
    if campo is None:
        return frame.sample(frac=1, random_state=S.get("semilla", 1))
    return frame.sort_values([campo, "id"], ascending=[direccion == "Ascendente", True], kind="stable")


f = ordenar(f, S.get("o_campo", "Rating"), S.get("o_dir", "Descendente"))


# ───────────────────────── Piezas de UI ─────────────────────────
def esc(x):
    return html.escape(str(x)).replace("$", "&#36;")


def img(url):
    return f'<img src="{esc(url) if url else PLACEHOLDER}" loading="lazy" referrerpolicy="no-referrer" alt="">'


def img_solo(url):
    return f'<img src="{esc(url)}" loading="lazy" referrerpolicy="no-referrer" alt="">'


def tile_html(r, nombres, check, favs=None, estrella=False, brillo=False):
    interior = img_solo(r.portada) if r.portada else '<div class="ph">🎵</div>'
    nom = f'<div class="nm">{esc(r.album)}<br><small>{esc(r.artista)}</small></div>' if nombres else ""
    if favs is None:                                   # mosaicos sin favoritos (Listas, Artista)
        marca = '<span class="ck">✓</span>' if (check and r.escuchado) else ""
        clase_gi = "gi"
    else:
        es_f = r.id in favs
        partes = ""
        if check and r.escuchado:
            partes += '<span class="okc">✓</span>'
        if estrella and es_f:
            partes += '<span class="fvt">★</span>'
        marca = f'<div class="mk">{partes}</div>' if partes else ""
        clase_gi = "gi fav" if (brillo and es_f) else "gi"
    return f'<div class="{clase_gi}" title="{esc(r.artista)} — {esc(r.album)}">{interior}{marca}{nom}</div>'


def tarjeta(r):
    chips = ""
    if r.rating > 0:                       # sin rating (0) no se muestra el chip
        chips += f'<span class="chip">⭐ {r.rating:.2f}</span>'
    if r.num_ratings > 0:
        chips += f'<span class="chip">👥 {r.num_ratings:,}</span>'
    if r.minutos > 0:
        chips += f'<span class="chip">⏱ {r.minutos} min</span>'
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


tab_lista, tab_listas, tab_mos, tab_art, tab_tops, tab_prog, tab_port, tab_add = st.tabs(
    ["📋 Lista", "📚 Listas", "🖼️ Mosaico", "🎤 Artista", "🏆 Tops", "📊 Progreso", "🛠️ Corregir", "➕ Agregar"]
)


def mostrar_albumes(frame, pref, firma_extra=""):
    firma = (len(frame), tuple(frame["id"].head(5)), firma_extra)
    if S.get(f"_firma{pref}") != firma:
        S[f"_firma{pref}"], S[f"pagina{pref}"] = firma, 1
    paginas = max(1, -(-len(frame) // POR_PAGINA))
    S[f"pagina{pref}"] = min(S.get(f"pagina{pref}", 1), paginas)

    def ir(delta):
        S[f"pagina{pref}"] = min(max(1, S[f"pagina{pref}"] + delta), paginas)

    def nav(sufijo):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.button("◀", key=f"prev{pref}{sufijo}", on_click=ir, args=(-1,), disabled=S[f"pagina{pref}"] <= 1)
            st.markdown(f"**Pág. {S[f'pagina{pref}']} / {paginas}** · {len(frame)} álbumes")
            st.button("▶", key=f"next{pref}{sufijo}", on_click=ir, args=(1,), disabled=S[f"pagina{pref}"] >= paginas)

    if frame.empty:
        st.info("Ningún álbum cumple esos filtros.")
        return
    nav("_top")
    ini = (S[f"pagina{pref}"] - 1) * POR_PAGINA
    for r in frame.iloc[ini : ini + POR_PAGINA].itertuples():
        with st.container(border=True):
            tarjeta(r)
            st.button(
                "↩️ Quitar de escuchados" if r.escuchado else "✅ Marcar como escuchado",
                key=f"b{pref}{r.id}",
                on_click=alternar,
                args=(r.id,),
                type="secondary" if r.escuchado else "primary",
                width="stretch",
            )
    nav("_bot")


def mostrar_grid(frame, cols, filas, gap, nombres, firma_extra="", pref="G", clase="gr", check=True,
                 favs=None, estrella=False, brillo=False, interactivo=False):
    por_pag = cols * filas
    firma = (len(frame), tuple(frame["id"].head(5)), firma_extra, cols, filas)
    if S.get(f"_firma{pref}") != firma:
        S[f"_firma{pref}"], S[f"pagina{pref}"] = firma, 1
    paginas = max(1, -(-len(frame) // por_pag))
    S[f"pagina{pref}"] = min(S.get(f"pagina{pref}", 1), paginas)

    def ir(delta):
        S[f"pagina{pref}"] = min(max(1, S[f"pagina{pref}"] + delta), paginas)

    def nav(sufijo):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.button("◀", key=f"prev{pref}{sufijo}", on_click=ir, args=(-1,), disabled=S[f"pagina{pref}"] <= 1)
            st.markdown(f"**Pág. {S[f'pagina{pref}']} / {paginas}** · {len(frame)} álbumes")
            st.button("▶", key=f"next{pref}{sufijo}", on_click=ir, args=(1,), disabled=S[f"pagina{pref}"] >= paginas)

    if frame.empty:
        st.info("Ningún álbum cumple esos filtros.")
        return
    if paginas > 1:
        nav("_top")
    ini = (S[f"pagina{pref}"] - 1) * por_pag
    pagina = frame.iloc[ini : ini + por_pag]
    if interactivo:     # cada portada lleva un botón invisible encima: un toque = favorito
        st.markdown(
            f"<style>.st-key-ig_{pref}{{display:grid!important;grid-template-columns:repeat({cols},1fr)!important;gap:{gap}px!important}}</style>",
            unsafe_allow_html=True,
        )
        with st.container(key=f"ig_{pref}"):
            for r in pagina.itertuples():
                with st.container(key=f"igc_{pref}_{r.id}"):
                    st.markdown(tile_html(r, nombres, check, favs, estrella, brillo), unsafe_allow_html=True)
                    st.button("☆", key=f"igb_{pref}_{r.id}", on_click=alternar_fav, args=(int(r.id),))
    else:
        celdas = [tile_html(r, nombres, check, favs, estrella, brillo) for r in pagina.itertuples()]
        st.markdown(
            f"<style>.{clase}{{grid-template-columns:repeat({cols},1fr);gap:{gap}px}}</style>"
            f'<div class="{clase}">{"".join(celdas)}</div>',
            unsafe_allow_html=True,
        )
    nav("_bot")


# ───────────────────────── Lista ─────────────────────────
with tab_lista:
    mostrar_albumes(f, "", (S.get("o_campo"), S.get("o_dir")))

# ───────────────────────── Listas guardadas ─────────────────────────
ETQ = {"f_texto": "Texto", "f_genero": "Género", "f_decada": "Década", "f_idioma": "Idioma", "f_rango": "Rango", "f_artista": "Artista",
       "f_bold_alb": "Álbum bolded", "f_bold_art": "Artista bolded", "f_inic": "Artista iniciado", "f_anio": "Año",
       "f_rating": "Rating", "f_min": "Minutos", "f_nr": "Mín. ratings"}


def resumen_filtros(L):
    out = []
    for k, val in L["filtros"].items():
        if isinstance(val, list) and k in ("f_anio", "f_rating", "f_min"):
            out.append(f"{ETQ[k]}: {val[0]}–{val[1]}")
        elif isinstance(val, list):
            out.append(f"{ETQ[k]}: {', '.join(map(str, val))}")
        else:
            out.append(f"{ETQ[k]}: {val}")
    return " · ".join(out)


def de_lista(L):
    return lambda k: L["filtros"].get(k, DEFAULTS[k])


with tab_listas:
    listas = _est["listas"]
    if not listas:
        st.info("Aún no tienes listas. Elige filtros en «🔎 Filtros y orden» (por ejemplo idioma, años y género) y pulsa «Guardar como lista».")
    else:
        filas = []
        for nom, L in listas.items():
            sub = df[mascara(de_lista(L), ignorar_estado=True)]
            filas.append({"Lista": nom, "Álbumes": len(sub), "Escuchados": int(sub["escuchado"].sum())})
        res = pd.DataFrame(filas)
        res["Avance"] = (res["Escuchados"] / res["Álbumes"].where(res["Álbumes"] > 0, 1) * 100).round(1)
        st.dataframe(res, hide_index=True, width="stretch",
                     column_config={"Avance": st.column_config.ProgressColumn("Avance", format="%.0f%%", min_value=0, max_value=100)})
        nombre = st.selectbox("Abrir lista", sorted(listas), key="lista_abierta")
        L = listas[nombre]
        sub = df[mascara(de_lista(L), ignorar_estado=True)]
        st.markdown(f"### {esc(nombre)}")
        if L.get("descripcion"):
            st.write(L["descripcion"])
        st.caption("Filtros: " + resumen_filtros(L))
        if len(sub):
            st.progress(sub["escuchado"].mean(), text=f"{int(sub['escuchado'].sum())} de {len(sub)} escuchados")
        with st.container(horizontal=True):
            st.button("🎛️ Cargar en el panel de filtros", on_click=cargar_lista_en_panel, args=(nombre,))
        with st.expander("🗑️ Eliminar esta lista"):
            ok = st.checkbox("Sí, eliminar la lista (los álbumes no se borran)", key=f"conf_{nombre}")
            st.button("Eliminar lista", on_click=eliminar_lista, args=(nombre,), disabled=not ok)
        est_l = st.radio("Mostrar", ["Todos", "Por escuchar", "Escuchados"], horizontal=True, key="lista_estado")
        if est_l == "Por escuchar":
            sub = sub[~sub["escuchado"]]
        elif est_l == "Escuchados":
            sub = sub[sub["escuchado"]]
        sub = ordenar(sub, *L.get("orden", ["Rating", "Descendente"]))
        vista = st.radio("Vista", ["Tarjetas", "Cuadrícula"], horizontal=True, key="lista_vista")
        if vista == "Cuadrícula":
            with st.expander("⚙️ Ajustes de la cuadrícula", expanded=True):
                g_cols = st.slider("Ancho (portadas por fila)", 2, 8, 4, key="g_cols")
                g_filas = st.slider("Alto (filas por página)", 1, 10, 4, key="g_filas")
                g_gap = st.slider("Espacio entre portadas (px)", 0, 16, 6, key="g_gap")
                g_nom = st.checkbox("Mostrar nombre sobre cada portada", key="g_nombres")
                g_chk = st.checkbox("Mostrar ✓ verde en los escuchados", value=True, key="g_check")
            mostrar_grid(sub, g_cols, g_filas, g_gap, g_nom, (nombre, est_l), check=g_chk)
        else:
            mostrar_albumes(sub, "L", (nombre, est_l))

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
        base_top = f[f[col] > 0] if col in ("rating", "num_ratings", "minutos") else f   # ignora los que no tienen el dato
        top = base_top.sort_values([col, "rating"], ascending=[asc, False]).head(n)
        for i, r in enumerate(top.itertuples(), 1):
            fila(i, r.portada, r.album, f"{r.artista} · {r.anio}" + (" · ✅" if r.escuchado else ""), fmt(r))
    else:
        g = f.groupby("artista").agg(
            albumes=("id", "count"),
            rating=("rating", lambda x: x[x > 0].mean()),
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
            g = g[(g["albumes"] >= 2) & g["rating"].notna()]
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
    st.download_button("⬇️ Respaldo completo (JSON)", serializar(_est).encode("utf-8"), "respaldo_albumes.json", "application/json")
    st.download_button("⬇️ Respaldo de escuchados (CSV)", lista.to_csv(index=False).encode("utf-8"), "escuchados.csv", "text/csv")


# ───────────────────────── Corregir (portada, artista, álbum, año) ─────────────────────────
with tab_port:
    def clave_portada(u):
        m = re.search(r"/images/cover/([0-9a-f]+)/", str(u))
        return m.group(1) if m else str(u).split("?")[0]

    df_k = df.assign(kp=df["portada"].map(lambda u: clave_portada(u) if u else ""))
    sin = df_k[df_k["portada"] == ""]
    repetidas = df_k[(df_k["kp"] != "") & df_k["kp"].duplicated(keep=False)]
    comparte = {}
    for _r in repetidas.itertuples():
        comparte.setdefault(_r.kp, []).append((_r.id, f"{_r.artista} — {_r.album}"))
    st.markdown(
        f"**{len(sin)}** álbumes sin portada de {len(df)} · **{len(comparte)}** portadas repetidas ({len(repetidas)} álbumes) · "
        f"{int(df['portada_manual'].sum())} puestas a mano · {int(df['editado'].sum())} álbumes con datos corregidos"
    )
    st.caption("Aquí puedes cambiar el artista, el álbum, el año, el idioma y la portada. Para la portada: busca la imagen, copia su dirección "
               "(en el celular, mantén presionada la imagen → «Copiar dirección de la imagen») y pégala abajo.")
    modo = st.radio("Mostrar", ["Solo sin portada", "Portadas repetidas", "Todos"], horizontal=True, key="p_modo")
    q = st.text_input("Buscar artista o álbum", key="p_q")
    lp = sin if modo.startswith("Solo") else (repetidas if modo.startswith("Portadas") else df_k)
    if q.strip():
        t = q.strip().lower()
        lp = lp[lp["artista"].str.lower().str.contains(t, regex=False) | lp["album"].str.lower().str.contains(t, regex=False)]
    lp = lp.sort_values(["kp", "artista", "anio", "id"]) if modo.startswith("Portadas") else lp.sort_values(["artista", "anio", "id"])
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
            otros = [t for i, t in comparte.get(r.kp, []) if i != r.id]
            if otros:
                st.caption("🔁 Comparte portada con: " + "; ".join(otros[:4]) + (f" (+{len(otros) - 4} más)" if len(otros) > 4 else ""))
            if r.editado:
                o = original(r.id)
                st.caption(f"Original en el Excel: {o['artista']} — {o['album']} ({o['anio']})")
            for k, valor in (("ea", r.artista), ("eb", r.album), ("ey", int(r.anio)), ("ei", r.idioma)):
                if f"{k}{r.id}" not in st.session_state:
                    st.session_state[f"{k}{r.id}"] = valor
            st.text_input("Artista", key=f"ea{r.id}")
            st.text_input("Álbum", key=f"eb{r.id}")
            st.number_input("Año", min_value=1000, max_value=2100, step=1, key=f"ey{r.id}")
            st.selectbox("Idioma", sorted(set(df["idioma"].dropna().unique()) | {r.idioma}), key=f"ei{r.id}", accept_new_options=True)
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
            if not CLAVE_ELIM:
                with st.expander("🗑️ Eliminar este álbum"):
                    st.info("Para poder eliminar, agrega CLAVE_ELIMINAR (o APP_PASSWORD) en los Secrets de Streamlit.")
            elif st.button("🗑️ Eliminar este álbum", key=f"x{r.id}"):
                st.session_state[f"pin_del{r.id}"] = ""
                dialogo_eliminar(r.id, f"{r.album} — {r.artista}")
    with st.expander(f"🗑️ Papelera ({len(papelera)})"):
        if papelera.empty:
            st.caption("No hay álbumes eliminados.")
        for r in papelera.head(30).itertuples():
            st.markdown(f"**{esc(r.album)}** — {esc(r.artista)} ({r.anio})", unsafe_allow_html=True)
            st.button("♻️ Restaurar", key=f"rs{r.id}", on_click=restaurar_eliminado, args=(r.id,))
    st.divider()
    st.download_button("⬇️ Lista de álbumes sin portada (CSV)", sin[["id", "artista", "album", "anio"]].to_csv(index=False).encode("utf-8"), "sin_portada.csv", "text/csv")


# ───────────────────────── Agregar álbumes ─────────────────────────
def _norm(x):
    x = unicodedata.normalize("NFKD", str(x)).encode("ascii", "ignore").decode().lower()
    x = re.sub(r"\(.*?\)|\[.*?\]", " ", x)
    return re.sub(r"[^a-z0-9]+", " ", x).strip()


def _sim(a, b):
    return SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def buscar_portada(artista, album):
    try:
        for q in (f'artist:"{artista}" album:"{album}"', f"{artista} {album}"):
            r = requests.get("https://api.deezer.com/search/album", params={"q": q.replace("'", " "), "limit": 8}, timeout=10)
            r.raise_for_status()
            mejor, ms = "", 0.0
            for d in r.json().get("data", []):
                sc = 0.65 * _sim(album, d.get("title", "")) + 0.35 * _sim(artista, d.get("artist", {}).get("name", ""))
                if sc > ms and d.get("cover_medium"):
                    mejor, ms = d["cover_medium"], sc
            if ms >= 0.72:
                return mejor
    except Exception:
        pass
    return ""


def agregar_albumes(registros, buscar):
    """registros: lista de dicts con artista, album, anio (+ opcionales). Devuelve (agregados, duplicados)."""
    ag = _est["agregados"]
    existentes = {(_norm(a), _norm(b)): i for a, b, i in zip(todos["artista"], todos["album"], todos["id"])}
    vistos = set(existentes)
    n_esc = 0
    nuevo_id = max([100000] + list(ag.keys())) + 1
    n_ok, dup = 0, []
    barra = st.progress(0.0, text="Agregando…") if buscar and len(registros) > 1 else None
    for i, g in enumerate(registros, 1):
        clave_dup = (_norm(g["artista"]), _norm(g["album"]))
        if clave_dup in vistos:
            dup.append(f"{g['artista']} — {g['album']}")
            if g.get("escuchado") and clave_dup in existentes:   # ya existía: solo se marca como escuchado
                _id = existentes[clave_dup]
                if _id not in escuchados_efectivos():
                    _est["quitados"].discard(_id)
                    _est["escuchados"].add(_id)
                    n_esc += 1
            continue
        vistos.add(clave_dup)
        minutos = int(g.get("minutos") or 0)
        portada = (g.get("portada") or "").strip()
        if not portada and buscar:
            portada = buscar_portada(g["artista"], g["album"])
            time.sleep(0.12)
        ag[nuevo_id] = {
            "id": nuevo_id, "album": g["album"], "artista": g["artista"], "anio": int(g["anio"]),
            "decada": decada_de(g["anio"]), "minutos": minutos, "rango": rango_de(minutos) if minutos else "Sin dato",
            "idioma": (g.get("idioma") or "Sin dato"), "rating": float(g.get("rating") or 0.0),
            "num_ratings": int(g.get("num_ratings") or 0), "genero": (g.get("genero") or "Sin dato"),
            "bolded_artista": "NORMAL", "bolded_album": "NORMAL", "artista_iniciado": "NO INICIADO",
            "escuchado_excel": False, "portada": portada,
        }
        if g.get("escuchado"):
            _est["escuchados"].add(nuevo_id)
            n_esc += 1
        nuevo_id += 1
        n_ok += 1
        if barra:
            barra.progress(i / len(registros), text=f"Agregando {i} de {len(registros)}…")
    guardar_estado(_est)
    return n_ok, dup, n_esc


ALIAS = {
    "artista": ["artista", "artist"], "album": ["album", "álbum", "album_name", "disco"], "anio": ["anio", "año", "year"],
    "minutos": ["minutos", "minutes"], "genero": ["genero", "género", "genre"], "idioma": ["idioma", "language"],
    "rating": ["rating", "rym_rating"], "num_ratings": ["num_ratings", "ratings"], "portada": ["portada", "cover"],
    "estado": ["estado", "status"],
}

def procesar_csv(crudo, buscar):
    """Devuelve (mensaje, es_error)."""
    tabla = None
    for cod in ("utf-8-sig", "latin-1"):
        try:
            tabla = pd.read_csv(io.BytesIO(crudo), sep=None, engine="python", encoding=cod, dtype=str, keep_default_na=False)
            break
        except Exception:
            continue
    if tabla is None:
        return "No pude leer el archivo. Guárdalo como CSV y vuelve a intentarlo.", True
    cols = {c.strip().lower(): c for c in tabla.columns}
    mapa = {k: next((cols[a] for a in al if a in cols), None) for k, al in ALIAS.items()}
    faltan = [k for k in ("artista", "album", "anio") if not mapa[k]]
    if faltan:
        return "Faltan columnas obligatorias: " + ", ".join(faltan), True
    regs, malas = [], 0
    for _, fila_c in tabla.iterrows():
        g = {k: (fila_c[c].strip() if c else "") for k, c in mapa.items()}
        anio_n = pd.to_numeric(g["anio"], errors="coerce")
        if not g["artista"] or not g["album"] or pd.isna(anio_n) or not 1000 <= anio_n <= 2100:
            malas += 1
            continue
        g["anio"] = int(anio_n)
        g["escuchado"] = g["estado"].strip().lower().startswith("escuch")
        for k, tipo in (("minutos", int), ("num_ratings", int), ("rating", float)):
            n = pd.to_numeric(str(g[k]).replace(",", "."), errors="coerce")
            g[k] = tipo(n) if not pd.isna(n) else 0
        regs.append(g)
    ok, dup, n_esc = agregar_albumes(regs, buscar=buscar)
    partes = [f"{ok} álbumes agregados"]
    if n_esc:
        partes.append(f"{n_esc} marcados como escuchados")
    if dup:
        partes.append(f"{len(dup)} ya existían")
    if malas:
        partes.append(f"{malas} filas inválidas (faltan datos o el año no es válido)")
    return ". ".join(partes) + ".", False


with tab_add:
    if S.get("_msg_add"):
        st.success(S.pop("_msg_add"))
    st.markdown("**Agregar un álbum**")
    with st.form("form_add", clear_on_submit=True):
        c_artista = st.text_input("Artista *")
        c_album = st.text_input("Álbum *")
        c_anio = st.number_input("Año *", min_value=1000, max_value=2100, value=2000, step=1)
        c_min = st.number_input("Minutos (0 si no sabes)", min_value=0, max_value=1000, value=0, step=1)
        c_gen = st.selectbox("Género", opciones("genero"), index=None, accept_new_options=True, placeholder="Elige o escribe uno nuevo")
        c_idi = st.selectbox("Idioma", opciones("idioma"), index=None, accept_new_options=True, placeholder="Elige o escribe uno nuevo")
        c_rat = st.number_input("Rating (0 si no sabes)", min_value=0.0, max_value=5.0, value=0.0, step=0.01)
        c_nr = st.number_input("Nº de ratings (0 si no sabes)", min_value=0, value=0, step=100)
        c_por = st.text_input("Link de la portada (si lo dejas vacío, se busca sola)")
        c_esc = st.checkbox("Ya lo escuché")
        enviar = st.form_submit_button("➕ Agregar álbum", type="primary")
    if enviar:
        if not c_artista.strip() or not c_album.strip():
            st.error("El artista y el álbum son obligatorios.")
        elif c_por.strip() and not c_por.strip().lower().startswith("http"):
            st.error("El link de la portada debe empezar con http.")
        else:
            ok, dup, _ = agregar_albumes(
                [{"escuchado": c_esc, "artista": c_artista.strip(), "album": c_album.strip(), "anio": c_anio, "minutos": c_min, "genero": c_gen,
                  "idioma": c_idi, "rating": c_rat, "num_ratings": c_nr, "portada": c_por}],
                buscar=True,
            )
            if dup:
                st.warning("Ese álbum ya existe en tu lista (o en la Papelera).")
            else:
                S["_msg_add"] = f"«{c_album.strip()}» agregado."
                st.rerun()

    st.divider()
    st.markdown("**Agregar varios desde un CSV**")
    st.caption("Columnas obligatorias: artista, album, anio. Opcionales: minutos, genero, idioma, rating, num_ratings, portada y estado "
               "(escribe «Escuchado» para que entren ya marcados; si el álbum ya existe, solo se marca). "
               "Sirve CSV separado por comas o punto y coma.")
    plantilla = "artista,album,anio,minutos,genero,idioma,rating,num_ratings,portada,estado\nPortishead,Dummy,1994,49,Trip hop,English,3.95,50000,,Escuchado\n"
    st.download_button("⬇️ Descargar plantilla", plantilla.encode("utf-8"), "plantilla_albumes.csv", "text/csv")
    subido = st.file_uploader("Archivo CSV", type=["csv"])
    buscar_auto = st.checkbox("Buscar portadas automáticamente", value=True)
    if subido is not None and st.button("➕ Agregar los álbumes del archivo", type="primary"):
        msg, hay_error = procesar_csv(subido.getvalue(), buscar_auto)
        if hay_error:
            st.error(msg)
        else:
            S["_msg_add"] = msg
            st.rerun()


# ───────────────────────── Perfil de artista ─────────────────────────
with tab_art:
    conteo = df.groupby("artista").size()
    nombres_art = sorted(conteo.index, key=lambda x: (-int(conteo[x]), str(x).lower()))   # más álbumes primero
    elegido = st.selectbox(
        "Artista", nombres_art, index=None, key="a_sel",
        format_func=lambda a: f"{a} ({conteo[a]})", placeholder="Busca un artista…",
    )
    if not elegido:
        st.info("Elige un artista para ver su perfil: mosaico de portadas, sus álbumes, sus géneros y tu avance.")
    else:
        al = df[df["artista"] == elegido].sort_values(["anio", "album", "id"])
        n_tot, n_hec = len(al), int(al["escuchado"].sum())
        min_tot, min_hec = int(al["minutos"].sum()), int(al.loc[al["escuchado"], "minutos"].sum())
        st.markdown(f"## 🎤 {esc(elegido)}")
        estado_art = "🎤 ARTISTA INICIADO" if al["iniciado"].any() else "Aún no iniciado"
        st.caption(f"{estado_art} · {n_tot} álbumes · {al['anio'].min()}–{al['anio'].max()}")
        st.progress(n_hec / n_tot, text=f"Avance: {n_hec} de {n_tot} álbumes ({n_hec / n_tot:.0%})")
        with st.container(horizontal=True):
            st.metric("Escuchados", n_hec)
            st.metric("Por escuchar", n_tot - n_hec)
            if min_tot:
                st.metric("Horas por escuchar", f"{(min_tot - min_hec) / 60:.1f}")
            rates = al.loc[al["rating"] > 0, "rating"]
            if len(rates):
                st.metric("Rating promedio", f"{rates.mean():.2f}")

        # géneros que hizo (con tu avance en cada uno)
        gen = al.groupby("genero").agg(n=("id", "count"), h=("escuchado", "sum")).sort_values("n", ascending=False)
        chips = "".join(f'<span class="tag">{esc(g)} · {int(r.h)}/{int(r.n)}</span>' for g, r in gen.iterrows())
        st.markdown("**Géneros** (escuchados/álbumes)")
        st.markdown(f"<div>{chips}</div>", unsafe_allow_html=True)

        # mosaico
        st.markdown("**Mosaico**")
        cols_a = st.slider("Portadas por fila", 2, 6, 4, key="a_cols")
        nom_a = st.checkbox("Mostrar nombre sobre cada portada", key="a_nombres")
        chk_a = st.checkbox("Mostrar ✓ verde en los escuchados", value=True, key="a_check")
        celdas = []
        for r in al.itertuples():
            interior = img_solo(r.portada) if r.portada else '<div class="ph">🎵</div>'
            marca = '<span class="ck">✓</span>' if (chk_a and r.escuchado) else ""
            nom = f'<div class="nm">{esc(r.album)}<br><small>{r.anio}</small></div>' if nom_a else ""
            celdas.append(f'<div class="gi" title="{esc(r.album)} ({r.anio})">{interior}{marca}{nom}</div>')
        st.markdown(
            f"<style>.gra{{grid-template-columns:repeat({cols_a},1fr);gap:6px}}</style>"
            f'<div class="gra">{"".join(celdas)}</div>',
            unsafe_allow_html=True,
        )

        # sus álbumes
        st.markdown("**Álbumes**")
        ver = st.radio("Mostrar", ["Todos", "Por escuchar", "Escuchados"], horizontal=True, key="a_ver")
        lista_a = al if ver == "Todos" else (al[~al["escuchado"]] if ver == "Por escuchar" else al[al["escuchado"]])
        if lista_a.empty:
            st.caption("Ningún álbum en esta vista.")
        for r in lista_a.itertuples():
            with st.container(border=True):
                tarjeta(r)
                st.button(
                    "↩️ Quitar de escuchados" if r.escuchado else "✅ Marcar como escuchado",
                    key=f"bA{r.id}", on_click=alternar, args=(r.id,),
                    type="secondary" if r.escuchado else "primary", width="stretch",
                )


# ───────────────────────── Mosaico de TODOS los escuchados (con favoritos) ─────────────────────────
@st.fragment
def vista_mosaico(esc_df, m_ord, m_dir, m_cols, m_unica, m_filas, m_gap, m_nom, m_chk, m_star, m_glow, m_tocar, m_fp):
    favs = S["estado"]["favoritos"]                   # siempre el valor actual (se actualiza con cada toque)
    ids_esc = set(int(i) for i in esc_df["id"])
    n_esc, n_fav = len(esc_df), len(favs & ids_esc)
    st.markdown(f"**{n_esc}** escuchados · ⭐ **{n_fav}** favoritos ({n_fav / n_esc:.1%})")
    st.progress(n_fav / n_esc, text=f"{n_fav} de {n_esc} escuchados son favoritos")
    ver = st.radio("Ver", ["Todos", "⭐ Solo favoritos", "Sin favorito"], horizontal=True, key="m_ver")
    marco = esc_df
    if ver.startswith("⭐"):
        marco = marco[marco["id"].isin(favs)]
    elif ver == "Sin favorito":
        marco = marco[~marco["id"].isin(favs)]
    marco = ordenar(marco, m_ord, m_dir)
    if m_fp:
        marco = marco.assign(_f=marco["id"].isin(favs)).sort_values("_f", ascending=False, kind="stable").drop(columns="_f")
    filas_ef = max(1, -(-len(marco) // m_cols)) if m_unica else m_filas
    interactivo = m_tocar and m_cols * filas_ef <= 80
    if m_tocar and not interactivo:
        st.caption("Para marcar favoritos con un toque usa páginas de hasta 80 portadas (menos filas por página).")
    elif interactivo:
        st.caption("Toca una portada para marcarla o quitarla de favoritos.")
    mostrar_grid(marco, m_cols, filas_ef, m_gap, m_nom, (m_ord, m_dir, m_unica, ver, m_fp), pref="M", clase="grm", check=m_chk,
                 favs=favs, estrella=m_star, brillo=m_glow, interactivo=interactivo)
    if S.get("_sucio"):
        st.caption("⭐ Cambios de favoritos aún sin guardar en GitHub (se guardan solos en unos segundos).")
        st.button("💾 Guardar ahora", key="m_guardar", on_click=guardar_ahora)

    with st.expander("📊 Favoritos por género, década, idioma…"):
        dim = st.selectbox("Ver por", ["Género", "Década", "Idioma", "Duración (rango)"], key="m_dim")
        col = {"Género": "genero", "Década": "decada", "Idioma": "idioma", "Duración (rango)": "rango"}[dim]
        t = esc_df.assign(fav=esc_df["id"].isin(favs)).groupby(col).agg(Escuchados=("id", "count"), Favoritos=("fav", "sum")).reset_index()
        t["% favoritos"] = (t["Favoritos"] / t["Escuchados"] * 100).round(1)
        st.dataframe(t.sort_values("Escuchados", ascending=False).rename(columns={col: dim}), hide_index=True, width="stretch",
                     column_config={"% favoritos": st.column_config.ProgressColumn("% favoritos", format="%.1f%%", min_value=0, max_value=100)})

    with st.expander("⭐ Elegir favoritos desde una lista"):
        etiquetas = {int(r.id): f"{r.artista} — {r.album} ({r.anio})" for r in esc_df.itertuples()}
        S["m_favsel"] = sorted(favs & set(etiquetas), key=lambda i: etiquetas[i].lower())       # se mantiene al día con los toques
        st.multiselect("Favoritos", sorted(etiquetas, key=lambda i: etiquetas[i].lower()), key="m_favsel",
                       format_func=lambda i: etiquetas[i], on_change=aplicar_favoritos_multi, args=(list(etiquetas),))


with tab_mos:
    esc_df = df[df["escuchado"]]
    if esc_df.empty:
        st.info("Aún no has marcado álbumes como escuchados.")
    else:
        with st.expander("⚙️ Ajustes del mosaico", expanded=False):
            m_ord = st.selectbox("Ordenar por", list(ORDENES), index=list(ORDENES).index("Artista"), key="m_orden")
            m_dir = st.radio("Dirección", ["Ascendente", "Descendente"], horizontal=True, key="m_dir")
            m_fp = st.checkbox("⭐ Favoritos primero", key="m_favprim")
            m_cols = st.slider("Portadas por fila", 2, 10, 5, key="m_cols")
            m_unica = st.checkbox("Mostrar todos en una sola página", key="m_unica")
            m_filas = st.slider("Filas por página", 1, 15, 6, key="m_filas", disabled=m_unica)
            m_gap = st.slider("Espacio entre portadas (px)", 0, 16, 4, key="m_gap")
            m_nom = st.checkbox("Mostrar nombre sobre cada portada", key="m_nombres")
            m_chk = st.checkbox("Mostrar ✓ verde en los escuchados", value=True, key="m_check")
            m_star = st.checkbox("Mostrar ★ en los favoritos", value=True, key="m_estrella")
            m_glow = st.checkbox("Iluminar los favoritos", value=True, key="m_brillo")
            m_tocar = st.checkbox("Tocar una portada = marcar/quitar favorito", value=True, key="m_tocar")
        vista_mosaico(esc_df, m_ord, m_dir, m_cols, m_unica, m_filas, m_gap, m_nom, m_chk, m_star, m_glow, m_tocar, m_fp)
