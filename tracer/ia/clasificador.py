"""Propone la partida de un elemento. Nunca calcula montos.

Orden: caché local (data/ia_cache.json) → API de Claude (si hay clave) → sin propuesta.
La caché permite que la demo funcione sin internet.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from tracer.contratos import Apu, Elemento, Propuesta


def firma(el: Elemento) -> str:
    return f"{el.clase}|{el.nombre}|{el.material or ''}"


class Clasificador:
    def __init__(self, ruta_cache: str | Path, apus: dict[str, Apu]):
        self.ruta = Path(ruta_cache)
        self.cache = json.loads(self.ruta.read_text(encoding="utf-8")) if self.ruta.exists() else {}
        self.apus = apus

    def proponer(self, el: Elemento) -> Propuesta:
        if (c := self.cache.get(firma(el))):
            return Propuesta(el.guid, c["item"], c["descripcion"], c["confianza"],
                             tuple(tuple(a) for a in c.get("alternativas", [])), c.get("porque", ""), "cache")
        if os.getenv("ANTHROPIC_API_KEY"):
            try:
                return self._api(el)
            except Exception:
                pass
        return Propuesta(el.guid, None, "Sin propuesta", 0, (), "Sin caché ni conexión a la IA.", "cache")

    def _api(self, el: Elemento) -> Propuesta:
        import anthropic
        catalogo = "\n".join(f"{a.item} | {a.descripcion} | {a.unidad}" for a in self.apus.values())
        msg = anthropic.Anthropic().messages.create(
            model=os.getenv("TRACER_MODELO_CLASIFICADOR", "claude-haiku-5-5"), max_tokens=300,
            messages=[{"role": "user", "content":
                       "Asigna la partida (Norma Técnica de Metrados, Perú) a este elemento IFC. Responde SOLO JSON "
                       '{"item": código o null, "confianza": 0-100, "porque": "una oración", "alternativas": [[código, confianza]]}. '
                       f"No des montos.\nElemento: {el.clase}, nombre '{el.nombre}', material '{el.material}'.\n"
                       f"Catálogo:\n{catalogo}"}],
        )
        r = json.loads(msg.content[0].text)
        item = r.get("item") if r.get("item") in self.apus else None
        p = Propuesta(el.guid, item, self.apus[item].descripcion if item else "Sin propuesta confiable",
                      int(r.get("confianza", 0)) if item else 0,
                      tuple((a[0], int(a[1])) for a in r.get("alternativas", []) if a[0] in self.apus),
                      r.get("porque", ""), "api")
        self.cache[firma(el)] = {"item": p.item, "descripcion": p.descripcion, "confianza": p.confianza,
                                 "alternativas": [list(a) for a in p.alternativas], "porque": p.porque}
        self.ruta.write_text(json.dumps(self.cache, ensure_ascii=False, indent=2), encoding="utf-8")
        return p
