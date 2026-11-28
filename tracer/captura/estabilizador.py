"""Antirrebote por ranura.

Una ranura solo cambia de variante tras `n` cuadros SEGUIDOS viendo la misma variante nueva.
Si la ranura no se ve (mano encima, marcador tapado) o el cuadro es ambiguo, MANTIENE su
última variante confirmada (D-04: tapar un marcador no cambia el presupuesto) y la cuenta
de la variante candidata vuelve a cero.
"""
from __future__ import annotations


class Estabilizador:
    def __init__(self, n: int = 10, ranuras: dict[str, str] | None = None,
                 piezas: dict[str, int] | None = None):
        """`ranuras`/`piezas`: estado ya confirmado de partida (p. ej. la versión actual del motor)."""
        if n < 1:
            raise ValueError("n debe ser al menos 1")
        self.n = n
        self._confirmadas: dict[str, tuple[str, int | None]] = {
            r: (v, (piezas or {}).get(r)) for r, v in (ranuras or {}).items()}
        self._candidatos: dict[str, tuple[str, int, int]] = {}  # ranura -> (variante, marcador, cuenta)

    def actualizar(self, detectado: dict[str, tuple[str, int]]) -> bool:
        """Procesa un cuadro ({ranura: (variante, marcador)}). True si se confirmó algún cambio."""
        cambio = False
        for ranura in set(self._confirmadas) | set(self._candidatos) | set(detectado):
            visto = detectado.get(ranura)
            if visto is None:
                self._candidatos.pop(ranura, None)  # no visto: se mantiene lo confirmado
                continue
            variante, marcador = visto
            confirmada = self._confirmadas.get(ranura)
            if confirmada is not None and confirmada[0] == variante:
                self._candidatos.pop(ranura, None)
                continue
            previo = self._candidatos.get(ranura)
            cuenta = previo[2] + 1 if previo and previo[0] == variante else 1
            if cuenta >= self.n:
                self._confirmadas[ranura] = (variante, marcador)
                self._candidatos.pop(ranura, None)
                cambio = True
            else:
                self._candidatos[ranura] = (variante, marcador, cuenta)
        return cambio

    @property
    def ranuras(self) -> dict[str, str]:
        """Estado confirmado: {ranura: variante}."""
        return {r: v for r, (v, _) in sorted(self._confirmadas.items())}

    @property
    def piezas(self) -> dict[str, int]:
        """Marcador confirmado por ranura: {ranura: marcador}."""
        return {r: m for r, (_, m) in sorted(self._confirmadas.items()) if m is not None}

    def en_espera(self) -> dict[str, tuple[str, int]]:
        """Cambios aún sin confirmar: {ranura: (variante, cuadros seguidos)}."""
        return {r: (v, c) for r, (v, _, c) in self._candidatos.items()}
