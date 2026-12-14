"""Utilidades compartidas por las pruebas.

Los módulos del pipeline tienen nombres que empiezan con dígitos
(01_extraccion.py, ...), así que no se pueden importar con `import`;
se cargan por ruta.
"""
import importlib.util
from pathlib import Path

import pytest
from pymarc import Field, Indicators, Record, Subfield

RAIZ = Path(__file__).resolve().parent.parent


def cargar_etapa(nombre_archivo):
    ruta = RAIZ / "src" / "pipeline" / nombre_archivo
    spec = importlib.util.spec_from_file_location(ruta.stem.replace("0", "etapa_0", 1), ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture(scope="session")
def extraccion():
    return cargar_etapa("01_extraccion.py")


@pytest.fixture(scope="session")
def transformacion():
    return cargar_etapa("02_transformacion.py")


@pytest.fixture(scope="session")
def analisis():
    return cargar_etapa("03_analisis.py")


def campo(etiqueta, *pares, ind=(" ", " ")):
    """campo('650', 'a', 'Teología', 'x', 'Historia') -> Field de datos."""
    subcampos = [Subfield(pares[i], pares[i + 1]) for i in range(0, len(pares), 2)]
    return Field(tag=etiqueta, indicators=Indicators(*ind), subfields=subcampos)


def registro(id_control, *campos):
    """Registro MARC mínimo; id_control=None omite el 001."""
    r = Record()
    if id_control is not None:
        r.add_field(Field(tag="001", data=id_control))
    for c in campos:
        r.add_field(c)
    return r


@pytest.fixture
def grafos_vacios():
    grafos = {"manifestaciones": {}, "autoridades": {}, "conceptos": {}}
    indices = {"autoridades": {}, "conceptos": {}}
    return grafos, indices
