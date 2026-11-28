"""Fachada del núcleo. La interfaz, la cámara y el visor SOLO usan esta clase.

    m = Motor()                                   # carga data/ por defecto
    p = m.presupuesto(3)                          # Presupuesto de la versión 3
    v = m.aplicar_ranuras(EventoRanuras({"R1": "ancha"}, {"R1": 13}, "camara"))
    difs = m.comparar(3, v.version)
    m.suscribir(lambda version: ...)              # aviso cuando hay versión nueva (desde cualquier hilo)
"""
from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path

from tracer.contratos import Apu, Diferencia, Elemento, EventoRanuras, Presupuesto, Propuesta, Version
from tracer.core import ifc_reader, metrado, presupuesto
from tracer.core.versiones import RegistroVersiones
from tracer.ia import explicador
from tracer.ia.clasificador import Clasificador

DATA = Path(__file__).resolve().parents[2] / "data"


class Motor:
    def __init__(self, data: str | Path = DATA, ifc: str | Path | None = None, versiones: str | Path | None = None):
        self.data = Path(data)
        self.ruta_ifc = Path(ifc or os.getenv("TRACER_IFC") or self.data / "vivienda_demo.ifc")
        self.elementos: list[Elemento] = ifc_reader.leer(self.ruta_ifc)
        self._por_guid = {e.guid: e for e in self.elementos}
        self.plantillas = metrado.cargar_plantillas(self.data / "plantillas.json")
        # Las confirmaciones del revisor van en un archivo local, junto al historial de versiones y fuera de git:
        # así un ensayo de la demo no modifica plantillas.json (versionado) ni rompe las pruebas.
        self._ruta_confirmadas = Path(versiones).with_name("plantillas_confirmadas.json") if versiones             else self.data / "plantillas_confirmadas.json"
        if self._ruta_confirmadas.exists():
            confirmadas = set(json.loads(self._ruta_confirmadas.read_text(encoding="utf-8")))
            for p in self.plantillas:
                if p["item"] in confirmadas:
                    p["confirmada"] = True
        self.apus, self.manuales = presupuesto.cargar_apu(self.data / "apu.json")
        # Fork SEACE: precios transcritos de expedientes técnicos y confirmados por el revisor
        # (python -m tracer.ia.seace confirmar ...). Mismo lugar que las confirmaciones: fuera de git.
        self.ruta_precios = self._ruta_confirmadas.with_name("precios_confirmados.json")
        if self.ruta_precios.exists():
            confirmados, _ = presupuesto.cargar_apu(self.ruta_precios, estricto=False)
            self.apus.update({k: v for k, v in confirmados.items() if k in self.apus})
        self.ranuras = json.loads((self.data / "ranuras.json").read_text(encoding="utf-8"))
        self.registro = RegistroVersiones(versiones or self.data / "versiones.jsonl", self.data / "versiones_inicial.jsonl")
        self.ia = Clasificador(self.data / "ia_cache.json", self.apus)
        self._oyentes: list[Callable[[Version], None]] = []
        self._cache: dict[int, Presupuesto] = {}

    # --- consultas ---
    def elemento(self, guid: str) -> Elemento:
        return self._por_guid[guid]

    def apu(self, item: str) -> Apu:
        return self.apus[item]

    @property
    def versiones(self) -> list[Version]:
        return self.registro.todas

    def _origenes(self) -> dict[str, str]:
        out = {}
        for p in self.plantillas:
            if not p.get("confirmada", True):
                out[p["item"]] = "ia" if p.get("confianza", 0) >= 85 else "revisar"
        return out

    def presupuesto(self, version: int | None = None) -> Presupuesto:
        v = self.registro.get(version) if version else self.registro.actual
        if v.version not in self._cache:
            met = metrado.calcular(self.elementos, v.ranuras, self.plantillas)
            self._cache[v.version] = presupuesto.armar(v.version, met, self.apus, self.manuales, self._origenes())
        return self._cache[v.version]

    def comparar(self, antes: int, despues: int) -> list[Diferencia]:
        return presupuesto.comparar(self.presupuesto(antes), self.presupuesto(despues))

    def explicar(self, antes: int, despues: int) -> tuple[list[str], str, str]:
        """(informe técnico línea por línea, explicación, origen de la explicación)."""
        difs = self.comparar(antes, despues)
        texto, origen = explicador.explicar(difs, self.registro.get(despues).nota)
        return explicador.informe_tecnico(difs), texto, origen

    def pendientes_ia(self) -> list[Propuesta]:
        """Elementos sin plantilla o con plantilla no confirmada, en la versión actual."""
        estado = self.registro.actual.ranuras
        sin = metrado.sin_plantilla(self.elementos, estado, self.plantillas)
        no_conf = [e for e in self.elementos if ifc_reader.activo(e, estado)
                   and any(not p.get("confirmada", True) for p in metrado.plantilla_de(e, self.plantillas))]
        return [self.ia.proponer(e) for e in no_conf + sin]

    # --- acciones ---
    def suscribir(self, fn: Callable[[Version], None]) -> None:
        self._oyentes.append(fn)

    def aplicar_ranuras(self, evento: EventoRanuras, nota: str = "") -> Version | None:
        """Única entrada para la cámara y el plan B. Crea versión nueva si el estado cambió."""
        desconocidas = {r: v for r, v in evento.ranuras.items()
                        if r not in self.ranuras["ranuras"] or v not in self.ranuras["ranuras"][r]["variantes"]}
        if desconocidas:
            raise ValueError(f"Ranura o variante desconocida: {desconocidas}")
        v = self.registro.registrar(evento, nota)
        if v:
            for fn in self._oyentes:
                fn(v)
        return v

    def confirmar_plantilla(self, item: str) -> None:
        """El revisor confirma una partida propuesta por la IA: la plantilla queda como regla."""
        for p in self.plantillas:
            if p["item"] == item:
                p["confirmada"] = True
        previas = set(json.loads(self._ruta_confirmadas.read_text(encoding="utf-8"))) if self._ruta_confirmadas.exists() else set()
        self._ruta_confirmadas.write_text(json.dumps(sorted(previas | {item}), ensure_ascii=False), encoding="utf-8")
        self._cache.clear()
