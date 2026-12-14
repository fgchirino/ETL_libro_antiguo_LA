"""Etapa 2: de registros MARC a grafos JSON (manifestaciones, autoridades, conceptos)."""
import json

import pymarc
import pytest

from config.mapeo import MAPEO_AUTORIDADES, MAPEO_CONCEPTOS, MAPEO_LOD
from tests.conftest import campo, registro


# --- obtener_subcampos_dict -------------------------------------------------

def test_subcampos_simples(transformacion):
    f = campo("245", "a", "Summa theologica", "c", "Thomas Aquinas")
    assert transformacion.obtener_subcampos_dict(f) == {"a": "Summa theologica", "c": "Thomas Aquinas"}


def test_subcampo_repetido_se_vuelve_lista(transformacion):
    f = campo("650", "a", "Teología", "x", "Historia", "x", "Siglo XVII")
    assert transformacion.obtener_subcampos_dict(f)["x"] == ["Historia", "Siglo XVII"]


def test_division_por_caracter_configurado(transformacion):
    f = campo("650", "a", "Teología -- Historia -- Fuentes")
    resultado = transformacion.obtener_subcampos_dict(f, split_char="--")
    assert resultado["a"] == ["Teología", "Historia", "Fuentes"]


def test_sin_caracter_de_division_no_se_divide(transformacion):
    f = campo("650", "a", "Teología -- Historia")
    assert transformacion.obtener_subcampos_dict(f)["a"] == "Teología -- Historia"


# --- extraer_grafo_registro -------------------------------------------------

def test_registro_sin_001_se_descarta(transformacion, grafos_vacios):
    grafos, indices = grafos_vacios
    r = registro(None, campo("245", "a", "Sin identificador"))
    assert transformacion.extraer_grafo_registro(r, "bnmm", grafos, indices) is False
    assert grafos["manifestaciones"] == {}


def test_nodo_de_manifestacion(transformacion, grafos_vacios):
    grafos, indices = grafos_vacios
    r = registro(
        "000123",
        campo("245", "a", "Summa theologica", "h", "[texto]"),
        campo("260", "a", "Lugduni :", "b", "Anisson,", "c", "1663."),
    )
    assert transformacion.extraer_grafo_registro(r, "bnmm", grafos, indices) is True
    nodo = grafos["manifestaciones"]["bnmm_000123"]
    assert nodo["Fuente_Origen"] == "BNMM"
    assert nodo["ID_Catalogo"] == "000123"
    # El 245 solo conserva los subcampos pedidos en MAPEO_MARC (sin $h)
    assert nodo["titulo_completo"] == [{"etiqueta": "245", "subcampos": {"a": "Summa theologica"}}]
    # Un mismo 260 alimenta tres columnas distintas
    assert nodo["lugar_publicacion"][0]["subcampos"] == {"a": "Lugduni :"}
    assert nodo["editorial"][0]["subcampos"] == {"b": "Anisson,"}
    assert nodo["fecha_publicacion"][0]["subcampos"] == {"c": "1663."}


def test_etiquetas_relacionales_no_se_copian_como_columnas(transformacion, grafos_vacios):
    """100/700/650… van al grafo como vínculos, no como texto dentro de la manifestación."""
    grafos, indices = grafos_vacios
    r = registro("1", campo("100", "a", "Thomas Aquinas"), campo("650", "a", "Teología"))
    transformacion.extraer_grafo_registro(r, "bnmm", grafos, indices)
    nodo = grafos["manifestaciones"]["bnmm_1"]
    assert "responsabilidad_principal_personal" not in nodo
    assert "materias" not in nodo
    assert len(nodo["autoridades_vinculadas"]) == 1
    assert len(nodo["conceptos_vinculados"]) == 1


def test_autoridad_tipada_segun_configuracion(transformacion, grafos_vacios):
    grafos, indices = grafos_vacios
    r = registro("1", campo("710", "a", "Colegio de San Ignacio"))
    transformacion.extraer_grafo_registro(r, "bnmm", grafos, indices)
    (nodo,) = grafos["autoridades"].values()
    assert nodo["tipo_entidad"] == MAPEO_AUTORIDADES["710"]["entidad"]
    assert nodo["etiqueta_origen"] == "710"
    assert nodo["sameAs"] == {"viaf": None, "wikidata": None}


def test_concepto_tipado_y_dividido(transformacion, grafos_vacios):
    grafos, indices = grafos_vacios
    r = registro("1", campo("651", "a", "Buenos Aires -- Historia"))
    transformacion.extraer_grafo_registro(r, "bnmm", grafos, indices)
    (nodo,) = grafos["conceptos"].values()
    assert nodo["tipo_entidad"] == MAPEO_CONCEPTOS["651"]["entidad"]
    assert nodo["subcampos"]["a"] == ["Buenos Aires", "Historia"]
    assert "sameAs" not in nodo


def test_autoridad_compartida_se_deduplica_entre_registros(transformacion, grafos_vacios):
    grafos, indices = grafos_vacios
    for id_ in ("1", "2"):
        r = registro(id_, campo("100", "a", "Thomas Aquinas"))
        transformacion.extraer_grafo_registro(r, "bnmm", grafos, indices)
    assert len(grafos["autoridades"]) == 1
    (id_aut, nodo), = grafos["autoridades"].items()
    assert id_aut == "aut_00001"
    assert nodo["frecuencia"] == 2
    for manif in grafos["manifestaciones"].values():
        assert manif["autoridades_vinculadas"] == ["aut_00001"]


def test_mismo_registro_en_dos_fuentes_son_manifestaciones_distintas(transformacion, grafos_vacios):
    grafos, indices = grafos_vacios
    transformacion.extraer_grafo_registro(registro("7"), "bnmm", grafos, indices)
    transformacion.extraer_grafo_registro(registro("7"), "bne", grafos, indices)
    assert set(grafos["manifestaciones"]) == {"bnmm_7", "bne_7"}


@pytest.mark.parametrize("etiqueta, regla", [(e, r) for e, reglas in MAPEO_LOD.items() for r in reglas])
def test_uris_lod_desde_identificadores(transformacion, grafos_vacios, etiqueta, regla):
    grafos, indices = grafos_vacios
    r = registro("1", campo(etiqueta, "a", f"{regla['prefijo_origen']} 12345"))
    transformacion.extraer_grafo_registro(r, "bnmm", grafos, indices)
    nodo = grafos["manifestaciones"]["bnmm_1"]
    assert nodo[regla["columna_destino"]] == f"{regla['uri_base']}12345"


# --- generar_vista_tabular --------------------------------------------------

def test_vista_tabular(transformacion, grafos_vacios, tmp_path):
    import pandas as pd

    grafos, indices = grafos_vacios
    r = registro(
        "1",
        campo("245", "a", "Summa", "b", "theologica"),
        campo("100", "a", "Thomas Aquinas"),
        campo("035", "a", "(OCoLC)999"),
    )
    transformacion.extraer_grafo_registro(r, "bnmm", grafos, indices)
    salida = tmp_path / "vista.tsv"
    assert transformacion.generar_vista_tabular(grafos["manifestaciones"], salida) == 1
    fila = pd.read_csv(salida, sep="\t", dtype=str).iloc[0]
    assert fila["ID_Manifestacion"] == "bnmm_1"
    assert fila["titulo_completo"] == "Summa theologica"
    assert fila["Autoridades_IDs"] == "aut_00001"
    assert fila["uri_oclc"].endswith("999")


# --- procesar_archivos (orquestador incremental) ----------------------------

@pytest.fixture
def carpetas(transformacion, tmp_path, monkeypatch):
    raw, interim, procesada = (tmp_path / n for n in ("raw", "interim", "procesada"))
    for d in (raw, interim, procesada):
        d.mkdir()
    monkeypatch.setattr(transformacion, "DIR_RAW", str(raw))
    monkeypatch.setattr(transformacion, "DIR_INTERIM", str(interim))
    monkeypatch.setattr(transformacion, "DIR_PROCESADA", str(procesada))
    return raw, interim, procesada


def escribir_mrc(ruta, *registros):
    with open(ruta, "wb") as f:
        w = pymarc.MARCWriter(f)
        for r in registros:
            w.write(r)


def escribir_marcxml(ruta, *registros):
    with open(ruta, "wb") as f:
        w = pymarc.XMLWriter(f)
        for r in registros:
            w.write(r)
        w.close(close_fh=False)


def leer(procesada, nombre):
    return json.loads((procesada / f"{nombre}.json").read_text(encoding="utf-8"))


def test_orquestador_lee_mrc_y_marcxml(transformacion, carpetas):
    raw, interim, procesada = carpetas
    escribir_mrc(raw / "registros_bnmm_20260101_000000.mrc", registro("1", campo("100", "a", "Thomas Aquinas")))
    escribir_marcxml(raw / "registros_bne_20260101_000000.xml", registro("2", campo("100", "a", "Thomas Aquinas")))

    transformacion.procesar_archivos()

    assert set(leer(procesada, "manifestaciones")) == {"bnmm_1", "bne_2"}
    assert leer(procesada, "autoridades")["aut_00001"]["frecuencia"] == 2
    assert (procesada / "manifestaciones_analitica.tsv").exists()
    estado = json.loads((interim / "estado_transformacion.json").read_text())
    assert sorted(estado["archivos"]) == ["registros_bne_20260101_000000.xml", "registros_bnmm_20260101_000000.mrc"]


def test_orquestador_es_incremental(transformacion, carpetas):
    """Un archivo ya procesado no se vuelve a contar; uno nuevo se agrega al grafo existente."""
    raw, _, procesada = carpetas
    escribir_mrc(raw / "registros_bnmm_a.mrc", registro("1", campo("100", "a", "Thomas Aquinas")))
    transformacion.procesar_archivos()
    transformacion.procesar_archivos()  # sin archivos nuevos: no cambia nada
    assert leer(procesada, "autoridades")["aut_00001"]["frecuencia"] == 1

    escribir_mrc(raw / "registros_bnmm_b.mrc", registro("2", campo("100", "a", "Thomas Aquinas")))
    transformacion.procesar_archivos()
    assert set(leer(procesada, "manifestaciones")) == {"bnmm_1", "bnmm_2"}
    assert leer(procesada, "autoridades")["aut_00001"]["frecuencia"] == 2
