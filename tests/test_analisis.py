"""Etapa 3: limpieza de fechas, lugares y editores; coherencia con la etapa 2."""
import pytest

from config import analisis as cfg
from config.mapeo import MAPEO_AUTORIDADES, MAPEO_CONCEPTOS


# --- Fechas -------------------------------------------------------------------

@pytest.mark.parametrize("cruda, esperado", [
    ("1663.", 1663),
    ("[1663]", 1663),
    ("M.DC.LXIII [1663]", 1663),
    ("Anno 1701-1705", 1701),     # toma el primer año
    ("s.a.", None),
    ("", None),
    (None, None),
    ("2026", None),               # fuera del rango plausible (> 2000)
])
def test_limpiar_fecha(analisis, cruda, esperado):
    assert analisis.limpiar_fecha_marc(cruda) == esperado


# --- Lugares ------------------------------------------------------------------

def test_lugar_latino_normalizado_por_configuracion(analisis):
    variante, normal = next(iter(cfg.NORMALIZACION_LUGARES.items()))
    assert analisis.limpiar_lugar_marc(f"{variante.title()} :") == normal


def test_lugar_con_prefijo_configurado(analisis):
    assert analisis.limpiar_lugar_marc("Impresso en Lugduni") == "Lyon"


@pytest.mark.parametrize("vacio", [None, "", "[ : ]"])
def test_lugar_vacio_es_sin_lugar(analisis, vacio):
    assert analisis.limpiar_lugar_marc(vacio) == "S.l."


def test_lugar_desconocido_queda_en_tipo_titulo(analisis):
    assert analisis.limpiar_lugar_marc("[ciudad imaginaria] :") == "Ciudad Imaginaria"


# --- Editores -----------------------------------------------------------------

def test_editor_agrupado_en_su_familia(analisis):
    familia, variantes = next(iter(cfg.AGRUPACION_EDITORES.items()))
    assert analisis.normalizar_familia_editor(f"sumptibus {variantes[0].lower()} et soc.") == familia


def test_editor_sin_familia_se_conserva(analisis):
    assert analisis.normalizar_familia_editor("juan pérez") == "Juan Pérez"


# --- Orden estable ------------------------------------------------------------

def test_top_estable_desempata_alfabeticamente(analisis):
    serie = analisis.obtener_top_estable(["b", "a", "c", "c"])
    assert list(serie.index) == ["c", "a", "b"]
    assert list(serie.values) == [2, 1, 1]


# --- construir_df_base lee lo que produce la etapa 2 --------------------------

def test_df_base_desde_manifestaciones(analisis):
    manifs = {
        "bnmm_1": {
            "Fuente_Origen": "BNMM",
            "fecha_publicacion": [{"etiqueta": "260", "subcampos": {"c": "1663."}}],
            "lugar_publicacion": [{"etiqueta": "260", "subcampos": {"a": "Lugduni :"}}],
        },
        "bne_2": {"Fuente_Origen": "BNE"},
    }
    df = analisis.construir_df_base(manifs).set_index("ID_Manifestacion")
    assert df.loc["bnmm_1", "Anio"] == 1663
    assert df.loc["bnmm_1", "Lugar"] == "Lyon"
    assert df.loc["bne_2", "Lugar"] == "S.l."


# --- Coherencia entre configuraciones -----------------------------------------

def tipos_producidos():
    return {r["entidad"] for r in {**MAPEO_AUTORIDADES, **MAPEO_CONCEPTOS}.values()}


@pytest.mark.xfail(strict=True, reason=(
    "Defecto conocido: CLASES_PERMITIDAS (config/analisis.py) usa 'Geografico', "
    "'Obra/Titulo' y 'Topico_Otro', pero la etapa 2 produce 'Lugar_Geografico' y 'Obra' "
    "(config/mapeo.py). Las entidades 651 y 630 quedan fuera de la red semántica."
))
def test_clases_de_la_red_existen_en_la_transformacion():
    assert set(cfg.CLASES_PERMITIDAS) <= tipos_producidos()
