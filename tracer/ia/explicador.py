"""Explica una variación de costo. Los números salen del motor; la IA solo redacta.

Si hay clave de API, la IA puede reescribir el texto, pero se descarta cualquier versión
que contenga un número que no esté en el texto base (regla: la IA nunca inventa montos).
"""
from __future__ import annotations

import os
import re
from decimal import Decimal

from tracer.contratos import Diferencia


def soles(x: Decimal) -> str:
    signo = "▲ +" if x > 0 else ("▼ −" if x < 0 else "±")
    return f"{signo}S/ {abs(x):,.2f}"


def informe_tecnico(difs: list[Diferencia]) -> list[str]:
    out = []
    for df in difs:
        dm = df.metrado_despues - df.metrado_antes
        out.append(f"{df.item} {df.descripcion}: {df.metrado_antes:,.2f} → {df.metrado_despues:,.2f} {df.unidad} "
                   f"({'+' if dm >= 0 else '−'}{abs(dm):,.2f} × {df.precio_unitario:,.2f}) = {soles(df.variacion)}")
    return out


def explicacion_base(difs: list[Diferencia]) -> str:
    if not difs:
        return "Sin variación de costo entre las dos versiones."
    neto = sum((df.variacion for df in difs), Decimal(0))
    partes = [f"{df.descripcion.split(',')[0].lower()} {soles(df.variacion)}" for df in difs]
    return f"Variación neta de costo directo: {soles(neto)}. Cambian: " + "; ".join(partes) + "."


_NUM = re.compile(r"\d[\d,]*\.?\d*")


def explicar(difs: list[Diferencia], contexto: str = "") -> tuple[str, str]:
    """Devuelve (texto, origen). origen = 'plantilla' o 'api'."""
    base = explicacion_base(difs)
    # La redacción con IA puede cambiar signos o atribuciones aunque conserve los dígitos (revisión de Codex):
    # solo se activa a propósito con TRACER_IA_REDACCION=1.
    if not os.getenv("ANTHROPIC_API_KEY") or os.getenv("TRACER_IA_REDACCION") != "1" or not difs:
        return base, "plantilla"
    try:
        import anthropic
        msg = anthropic.Anthropic().messages.create(
            model=os.getenv("TRACER_MODELO_TEXTO", "claude-sonnet-5-5"), max_tokens=400,
            messages=[{"role": "user", "content":
                       "Reescribe para un ingeniero civil, en español, en 2-3 oraciones, sin agregar ni cambiar "
                       f"ningún número. Contexto: {contexto}\nTexto:\n{base}\n" + "\n".join(informe_tecnico(difs))}],
        )
        texto = msg.content[0].text.strip()
        permitidos = set(_NUM.findall(base + " ".join(informe_tecnico(difs)) + contexto))
        if any(n not in permitidos for n in _NUM.findall(texto)):
            return base, "plantilla"  # inventó o alteró un número: se descarta
        return texto, "api"
    except Exception:
        return base, "plantilla"
