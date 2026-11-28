"""Contratos compartidos entre módulos. Fuente única: si cambia algo aquí, avisa a Claude (integrador).

Ver docs/CONTRATOS.md para la explicación en palabras.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

# Estado de la maqueta/obra: ranura -> variante activa. Ej.: {"R1": "ancha", "R2": "ceramico"}
EstadoRanuras = dict[str, str]
Fuente = Literal["modelo", "contrato", "camara", "manual", "escaneo"]


@dataclass(frozen=True)
class Elemento:
    """Un elemento del IFC, ya leído."""
    guid: str                      # GlobalId del IFC
    clase: str                     # IfcWall, IfcWindow, ...
    nombre: str
    material: str | None
    nivel: str | None
    cantidades: dict[str, float]   # de BaseQuantities: Length, Height, Width, Area, NetArea...
    ranura: str | None = None      # si es una pieza intercambiable: "R1"
    variante: str | None = None    # "normal", "ancha", ...
    marcador: int | None = None    # ID ArUco de la pieza
    anfitrion: str | None = None   # GlobalId del muro que lo aloja (ventanas, puertas)


@dataclass(frozen=True)
class LineaMetrado:
    item: str            # código de partida, ej. "05.01.01"
    descripcion: str     # "Muro eje A (1–3)" o "Vano de ventana V-2"
    guid: str | None     # elemento que la origina (None si es manual)
    veces: Decimal       # negativo = descuento
    largo: Decimal | None
    ancho: Decimal | None
    alto: Decimal | None
    parcial: Decimal     # veces × dimensiones, con signo
    regla: str           # id de la plantilla aplicada


@dataclass(frozen=True)
class Insumo:
    codigo: str
    descripcion: str
    unidad: str
    tipo: Literal["mano_obra", "material", "equipo"]
    cantidad: Decimal
    precio: Decimal
    fuente: str

    @property
    def parcial(self) -> Decimal:
        return (self.cantidad * self.precio).quantize(Decimal("0.01"))


@dataclass(frozen=True)
class Apu:
    item: str
    descripcion: str
    unidad: str
    precio_unitario: Decimal
    insumos: tuple[Insumo, ...] = ()
    fuente: str = "[por confirmar]"


@dataclass(frozen=True)
class Partida:
    item: str
    descripcion: str
    unidad: str
    metrado: Decimal
    precio_unitario: Decimal
    parcial: Decimal
    origen: Literal["regla", "ia", "revisar", "manual"]
    lineas: tuple[LineaMetrado, ...] = ()


@dataclass(frozen=True)
class Presupuesto:
    version: int
    partidas: tuple[Partida, ...]
    costo_directo: Decimal
    gastos_generales: Decimal   # 10 % del CD
    utilidad: Decimal           # 8 % del CD
    igv: Decimal                # 18 % de (CD + GG + U)
    total: Decimal


@dataclass(frozen=True)
class Version:
    """Una línea de versiones.jsonl (contrato D-04)."""
    version: int
    ts: str                      # ISO 8601
    piezas: dict[str, int]       # ranura -> marcador detectado
    fuente: Fuente
    ranuras: EstadoRanuras       # ranura -> variante
    nota: str = ""


@dataclass(frozen=True)
class Diferencia:
    item: str
    descripcion: str
    unidad: str
    metrado_antes: Decimal
    metrado_despues: Decimal
    precio_unitario: Decimal
    variacion: Decimal           # (después − antes) × P.U., con signo
    guids: tuple[str, ...] = ()  # elementos que causan el cambio


@dataclass(frozen=True)
class Propuesta:
    """Partida propuesta por la IA para un elemento. La IA nunca calcula montos."""
    guid: str
    item: str | None
    descripcion: str
    confianza: int               # 0–100
    alternativas: tuple[tuple[str, int], ...] = ()
    porque: str = ""
    origen: Literal["api", "cache", "regla"] = "cache"
    estado: Literal["propuesta", "confirmada"] = "propuesta"


@dataclass
class EventoRanuras:
    """Lo que envían la cámara y el plan B al núcleo: misma función para ambos."""
    ranuras: EstadoRanuras
    piezas: dict[str, int] = field(default_factory=dict)
    fuente: Fuente = "manual"
