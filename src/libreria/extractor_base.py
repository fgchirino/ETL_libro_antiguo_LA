from abc import ABC, abstractmethod
from typing import Set

class ExtractorBase(ABC):
    """
    Clase abstracta que define el contrato estándar para cualquier
    motor de extracción (Z39.50, API REST, OAI-PMH, etc.).
    """
    def __init__(self, config_institucion: dict):
        self.config = config_institucion

    @abstractmethod
    def extraer_ids(self, ruta_fuente: str) -> Set[str]:
        """
        Lee el archivo de origen (ej. TSV) y extrae los identificadores únicos
        aplicando las reglas de la configuración de la institución.
        """
        pass

    @abstractmethod
    def descargar_registros(self, ids: Set[str], ruta_destino: str) -> Set[str]:
        """
        Ejecuta la extracción contra el servidor remoto y persiste
        los resultados crudos en data/raw. Retorna el subconjunto de `ids`
        efectivamente obtenidos (vacío si no se obtuvo ninguno), para que el
        orquestador registre solo esos y reintente el resto en la próxima corrida.
        """
        pass