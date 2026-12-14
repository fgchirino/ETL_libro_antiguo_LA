"""Rehace la etapa 2 con los datos crudos locales y la compara con lo guardado.

data/ no está en git: si falta, la prueba se saltea. Sirve para detectar que
un cambio de código o de config/mapeo.py altera los grafos ya generados.
"""
import json
import shutil
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parent.parent / "data"
CRUDOS = sorted(p for p in (DATA / "raw").glob("registros_*") if p.suffix in {".mrc", ".xml"}) if (DATA / "raw").exists() else []
GRAFOS = ("manifestaciones", "autoridades", "conceptos")


@pytest.mark.skipif(
    not CRUDOS or not all((DATA / "procesada" / f"{g}.json").exists() for g in GRAFOS),
    reason="faltan datos locales en data/raw o data/procesada",
)
def test_transformacion_reproduce_los_grafos_guardados(transformacion, tmp_path, monkeypatch):
    raw, interim, procesada = (tmp_path / n for n in ("raw", "interim", "procesada"))
    for d in (raw, interim, procesada):
        d.mkdir()
    for p in CRUDOS:
        shutil.copy(p, raw / p.name)
    monkeypatch.setattr(transformacion, "DIR_RAW", str(raw))
    monkeypatch.setattr(transformacion, "DIR_INTERIM", str(interim))
    monkeypatch.setattr(transformacion, "DIR_PROCESADA", str(procesada))

    transformacion.procesar_archivos()

    for g in GRAFOS:
        nuevo = json.loads((procesada / f"{g}.json").read_text(encoding="utf-8"))
        guardado = json.loads((DATA / "procesada" / f"{g}.json").read_text(encoding="utf-8"))
        assert nuevo == guardado, f"{g}.json cambió respecto de data/procesada"
