"""Registro único de versiones (D-04): solo este módulo asigna números y escribe versiones.jsonl."""
from __future__ import annotations

import json
import shutil
import threading
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from tracer.contratos import EventoRanuras, Version


class RegistroVersiones:
    def __init__(self, ruta: str | Path, inicial: str | Path | None = None):
        self.ruta = Path(ruta)
        if not self.ruta.exists() and inicial:
            shutil.copy(inicial, self.ruta)
        self._lock = threading.Lock()  # la cámara llama desde otro hilo
        try:
            self._versiones = [Version(**json.loads(l)) for l in self.ruta.read_text(encoding="utf-8").splitlines() if l.strip()] \
                if self.ruta.exists() else []
            if self.ruta.exists() and not self._versiones:
                raise ValueError("historial vacío")
        except (ValueError, TypeError, KeyError) as e:
            if not inicial:
                raise
            respaldo = self.ruta.with_suffix(f".danado-{datetime.now():%Y%m%d-%H%M%S}.jsonl")
            self.ruta.replace(respaldo)  # se conserva el archivo dañado para revisarlo
            shutil.copy(inicial, self.ruta)
            print(f"[tracer] historial dañado ({e}); respaldado en {respaldo.name} y reiniciado desde la semilla")
            self._versiones = [Version(**json.loads(l)) for l in self.ruta.read_text(encoding="utf-8").splitlines() if l.strip()]

    @property
    def todas(self) -> list[Version]:
        return list(self._versiones)

    @property
    def actual(self) -> Version:
        return self._versiones[-1]

    def get(self, n: int) -> Version:
        return next(v for v in self._versiones if v.version == n)

    def registrar(self, evento: EventoRanuras, nota: str = "") -> Version | None:
        """Crea una versión nueva solo si el estado cambió. Devuelve None si no hubo cambio."""
        with self._lock:
            estado = {**(self.actual.ranuras if self._versiones else {}), **evento.ranuras}
            if self._versiones and estado == self.actual.ranuras:
                return None
            v = Version(
                version=(self.actual.version + 1) if self._versiones else 1,
                ts=datetime.now().astimezone().isoformat(timespec="seconds"),
                piezas=dict(evento.piezas), fuente=evento.fuente, ranuras=estado, nota=nota,
            )
            with self.ruta.open("a", encoding="utf-8") as f:
                f.write(json.dumps(asdict(v), ensure_ascii=False) + "\n")
            self._versiones.append(v)
            return v
