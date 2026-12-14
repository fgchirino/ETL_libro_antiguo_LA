"""Etapa 1: configuración de instituciones, lectura de IDs y descarga (sin red)."""
import json
import subprocess

import pytest
import requests

from config.instituciones import CONFIG_INSTITUCIONES
from src.libreria.extractor_sru import ExtractorSRU
from src.libreria.extractor_z3950 import ExtractorZ3950

EXTRACTORES = [ExtractorSRU, ExtractorZ3950]


# --- Configuración ------------------------------------------------------------

@pytest.mark.parametrize("clave", sorted(CONFIG_INSTITUCIONES))
def test_cada_institucion_tiene_extractor_registrado(extraccion, clave):
    config = CONFIG_INSTITUCIONES[clave]
    assert config["tipo_extractor"] in extraccion.MAPEO_EXTRACTORES
    assert config.get("archivo_origen")
    assert config.get("parametros_red", {}).get("host")


@pytest.mark.parametrize("clave", sorted(CONFIG_INSTITUCIONES))
def test_estrategia_regex_trae_su_patron(clave):
    config = CONFIG_INSTITUCIONES[clave]
    if config.get("estrategia_extraccion") == "regex":
        assert config.get("parseo_entrada", {}).get("regex_id")


# --- extraer_ids (idéntico contrato en ambos extractores) ---------------------

@pytest.mark.parametrize("clase", EXTRACTORES)
def test_ids_directos(clase, tmp_path):
    fuente = tmp_path / "ids.tsv"
    fuente.write_text("990001\n\n  990002  \n990001\n", encoding="utf-8")
    assert clase({"estrategia_extraccion": "directa"}).extraer_ids(str(fuente)) == {"990001", "990002"}


@pytest.mark.parametrize("clase", EXTRACTORES)
def test_ids_por_regex(clase, tmp_path):
    fuente = tmp_path / "urls.tsv"
    fuente.write_text(
        "https://catalogo/x?doc_number=000123&base=BNA01\n"
        "sin id en esta línea\n"
        "https://catalogo/x?doc_number=000456\n",
        encoding="utf-8",
    )
    config = {"estrategia_extraccion": "regex", "parseo_entrada": {"regex_id": r"doc_number=(\d+)"}}
    assert clase(config).extraer_ids(str(fuente)) == {"000123", "000456"}


@pytest.mark.parametrize("clase", EXTRACTORES)
def test_regex_sin_patron_no_devuelve_nada(clase, tmp_path):
    fuente = tmp_path / "urls.tsv"
    fuente.write_text("doc_number=1\n", encoding="utf-8")
    assert clase({"estrategia_extraccion": "regex"}).extraer_ids(str(fuente)) == set()


@pytest.mark.parametrize("clase", EXTRACTORES)
def test_archivo_inexistente_no_rompe(clase, tmp_path):
    assert clase({}).extraer_ids(str(tmp_path / "no_existe.tsv")) == set()


# --- descargar_registros: SRU con la red simulada -----------------------------

RESPUESTA_SRU = """<?xml version="1.0"?>
<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/">
  <records><record><recordData>
    <record xmlns="http://www.loc.gov/MARC21/slim">
      <leader>00000nam a2200000 a 4500</leader>
      <controlfield tag="001">{id}</controlfield>
    </record>
  </recordData></record></records>
</searchRetrieveResponse>"""


class RespuestaFalsa:
    def __init__(self, status_code, text=""):
        self.status_code, self.text = status_code, text


@pytest.fixture
def config_bne():
    return CONFIG_INSTITUCIONES["bne"]


def test_sru_arma_una_coleccion_marcxml_legible(config_bne, tmp_path, monkeypatch):
    pedidas = []

    def get_falso(url, **kwargs):
        pedidas.append(url)
        doc_id = url.split("%22")[1]
        return RespuestaFalsa(200, RESPUESTA_SRU.format(id=doc_id))

    monkeypatch.setattr(requests, "get", get_falso)
    destino = tmp_path / "registros_bne_x.xml"
    assert ExtractorSRU(config_bne).descargar_registros({"111", "222"}, str(destino)) == {"111", "222"}
    assert len(pedidas) == 2
    assert all(u.startswith(config_bne["parametros_red"]["host"]) for u in pedidas)

    # La salida debe poder leerla la etapa 2
    import pymarc
    ids = {r["001"].data for r in pymarc.parse_xml_to_array(str(destino))}
    assert ids == {"111", "222"}


def test_sru_sin_ningun_registro_devuelve_vacio(config_bne, tmp_path, monkeypatch):
    """Antes devolvía True y los IDs quedaban marcados como descargados."""
    monkeypatch.setattr(requests, "get", lambda url, **kw: RespuestaFalsa(503))
    assert ExtractorSRU(config_bne).descargar_registros({"111"}, str(tmp_path / "x.xml")) == set()


def test_sru_devuelve_solo_los_obtenidos(config_bne, tmp_path, monkeypatch):
    def get_falso(url, **kwargs):
        doc_id = url.split("%22")[1]
        if doc_id == "222":
            raise requests.ConnectionError("caído")
        return RespuestaFalsa(200, RESPUESTA_SRU.format(id=doc_id))

    monkeypatch.setattr(requests, "get", get_falso)
    assert ExtractorSRU(config_bne).descargar_registros({"111", "222"}, str(tmp_path / "x.xml")) == {"111"}


# --- descargar_registros: Z39.50 con yaz-client simulado ----------------------

def test_z3950_envia_una_busqueda_por_id(tmp_path, monkeypatch):
    config = CONFIG_INSTITUCIONES["bnmm"]
    llamadas = []

    def run_falso(cmd, input, **kwargs):
        llamadas.append((cmd, input.decode("utf-8")))
        salida = "Search was a success.\nNumber of hits: 1, setno 1\n" * 2
        return subprocess.CompletedProcess(cmd, 0, salida.encode(), b"")

    monkeypatch.setattr(subprocess, "run", run_falso)
    destino = tmp_path / "registros_bnmm_x.mrc"
    assert ExtractorZ3950(config).descargar_registros({"000123", "000456"}, str(destino)) == {"000123", "000456"}

    (cmd, guion), = llamadas
    assert cmd[:2] == ["yaz-client", config["parametros_red"]["host"]]
    atributo = config["parametros_busqueda"]["atributo_id"]
    assert f"find @attr 1={atributo} 000123" in guion
    assert f"find @attr 1={atributo} 000456" in guion
    assert f"set_marcdump {destino}" in guion
    assert guion.rstrip().endswith("quit")


def test_z3950_sin_yaz_client_informa_fallo(tmp_path, monkeypatch):
    def run_falso(*a, **kw):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "run", run_falso)
    assert ExtractorZ3950(CONFIG_INSTITUCIONES["bnmm"]).descargar_registros({"1"}, str(tmp_path / "x.mrc")) == set()


def respuesta_yaz(*hits):
    salida = "".join(f"Number of hits: {n}, setno {i}\n" for i, n in enumerate(hits, 1))
    return lambda cmd, input, **kw: subprocess.CompletedProcess(cmd, 0, salida.encode(), b"")


def test_z3950_descarta_ids_sin_resultados(tmp_path, monkeypatch):
    # IDs ordenados: 000123 -> 1 hit, 000456 -> 0 hits
    monkeypatch.setattr(subprocess, "run", respuesta_yaz(1, 0))
    obtenidos = ExtractorZ3950(CONFIG_INSTITUCIONES["bnmm"]).descargar_registros({"000456", "000123"}, str(tmp_path / "x.mrc"))
    assert obtenidos == {"000123"}


def test_z3950_respuesta_incompleta_no_marca_nada(tmp_path, monkeypatch):
    """Si se cortó la conexión a mitad de camino, no se puede emparejar: se reintenta todo."""
    monkeypatch.setattr(subprocess, "run", respuesta_yaz(1))
    assert ExtractorZ3950(CONFIG_INSTITUCIONES["bnmm"]).descargar_registros({"1", "2"}, str(tmp_path / "x.mrc")) == set()


# --- Orquestador de la etapa 1: qué queda registrado en el historial ----------

class ExtractorFalso:
    """Simula un extractor: obtiene solo los IDs de `self.disponibles`."""
    disponibles = set()

    def __init__(self, config):
        pass

    def extraer_ids(self, ruta):
        return {"A", "B", "C"}

    def descargar_registros(self, ids, ruta_destino):
        obtenidos = ids & self.disponibles
        with open(ruta_destino, "w") as f:
            f.write("lote")
        return obtenidos


@pytest.fixture
def orquestador(extraccion, tmp_path, monkeypatch):
    (tmp_path / "data" / "raw").mkdir(parents=True)
    monkeypatch.setattr(extraccion, "__file__", str(tmp_path / "src" / "pipeline" / "01_extraccion.py"))
    monkeypatch.setattr(extraccion, "CONFIG_INSTITUCIONES", {"prueba": {"tipo_extractor": "FALSO", "archivo_origen": "ids.tsv"}})
    monkeypatch.setattr(extraccion, "MAPEO_EXTRACTORES", {"FALSO": ExtractorFalso})
    monkeypatch.setattr("sys.argv", ["01_extraccion.py", "--institucion", "prueba"])

    def correr(disponibles):
        monkeypatch.setattr(ExtractorFalso, "disponibles", set(disponibles))
        try:
            extraccion.main()
            codigo = 0
        except SystemExit as e:
            codigo = e.code or 0
        historial = tmp_path / "data" / "historial_descargas.json"
        registrados = set(json.loads(historial.read_text())["prueba"]) if historial.exists() else set()
        lotes = list((tmp_path / "data" / "raw").glob("registros_prueba_*"))
        return codigo, registrados, lotes

    return correr


def test_historial_registra_solo_lo_obtenido_y_reintenta_el_resto(orquestador):
    codigo, registrados, _ = orquestador({"A", "B"})
    assert codigo == 0 and registrados == {"A", "B"}
    codigo, registrados, _ = orquestador({"C"})  # segunda corrida: solo pide C
    assert codigo == 0 and registrados == {"A", "B", "C"}


def test_si_no_baja_nada_falla_sin_marcar_ni_dejar_lote_vacio(orquestador):
    codigo, registrados, lotes = orquestador(set())
    assert codigo == 1
    assert registrados == set()
    assert lotes == []
