"""Edición y montaje del video de demostración de Tracer (1920×1080, H.264, < 100 MB).

Lee `video/escenas.json` (generado junto a `video/guion.md` y `video/grabar.py`), recorta cada
toma, agrega placas de título/cierre, subtítulos en español con la paleta Tracer (#13233A,
#E8A33D, Segoe UI / Inter), rótulo permanente "Datos de ejemplo" y etiqueta visible cuando una
escena es simulada o sintética. Exporta a H.264 1080p (< 100 MB).

Uso:
    python video/editar.py
    python video/editar.py --plan video/escenas.json --salida video/salida/tracer_demo.mp4
    python video/editar.py --estricto --audio video/tomas/voz.wav --srt video/salida/tracer_demo.srt
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

RAIZ = Path(__file__).resolve().parents[1]
RUTA_LOGO_DEFECTO = RAIZ / "tracer" / "ui" / "recursos" / "tracer_simbolo.svg"
PLAN_POR_DEFECTO = RAIZ / "video" / "escenas.json"
SALIDA_POR_DEFECTO = RAIZ / "video" / "salida" / "tracer_demo.mp4"

MAX_MB = 100.0
DURACION_MIN_S = 60.0
DURACION_MAX_S = 90.0

# Paleta oficial de Tracer
COLOR_AZUL_MARINO = (19, 35, 58)        # #13233A
COLOR_AZUL_OSCURO = (13, 24, 41)        # #0D1829
COLOR_GRIS_PLACA = (74, 90, 112)        # #4A5A70
COLOR_GRIS_FONDO = (55, 65, 81)         # #374151
COLOR_AMBAR = (232, 163, 61)            # #E8A33D
COLOR_BLANCO = (255, 255, 255)          # #FFFFFF
COLOR_TEXTO_SUAVE = (212, 222, 235)     # #D4DEEB
COLOR_TEXTO_TENUE = (158, 176, 198)     # #9EB0C6


@dataclass(frozen=True)
class Subtitulo:
    desde: float
    hasta: float
    texto: str


@dataclass(frozen=True)
class Escena:
    id: str
    tipo: str  # "titulo" | "toma" (acepta alias "clip", "cierre")
    duracion: float | None = None
    archivo: str | None = None
    inicio: float = 0.0
    fin: float | None = None
    velocidad: float = 1.0
    ajuste: str = "contener"  # "contener" | "cubrir"
    texto: str = ""
    titulo: str = ""
    subtitulo: str = ""
    pie: str = ""
    logo: str | None = None
    simulado: bool = False
    etiqueta: str = ""
    mostrar_datos_ejemplo: bool = True
    subtitulos: tuple[Subtitulo, ...] = field(default_factory=tuple)


def _buscar_fuente(negrita: bool = False) -> Path | None:
    """Busca Segoe UI o Inter (o DejaVu Sans en Linux) para renderizado UTF-8 nítido."""
    carpetas = [
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
        Path.home() / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts",
        Path("/usr/share/fonts/truetype/dejavu"),
        Path("/usr/share/fonts/truetype/liberation"),
        Path("/usr/share/fonts/opentype/inter"),
    ]
    candidatas = (
        ["Inter-Bold.ttf", "Inter-SemiBold.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf"]
        if negrita
        else ["Inter-Regular.ttf", "Inter-Medium.ttf", "segoeui.ttf", "DejaVuSans.ttf", "arial.ttf"]
    )
    for nombre in candidatas:
        for carpeta in carpetas:
            ruta = carpeta / nombre
            if ruta.is_file():
                return ruta
    return None


def _cargar_fuente(tamano: int, negrita: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    ruta = _buscar_fuente(negrita=negrita)
    if ruta is not None:
        return ImageFont.truetype(str(ruta), max(8, tamano))
    return ImageFont.load_default()


def _resolver_ruta(ruta_str: str, base: Path) -> Path:
    p = Path(ruta_str)
    if p.is_absolute():
        return p
    desde_raiz = RAIZ / p
    if desde_raiz.exists():
        return desde_raiz
    return base / p


def _renderizar_logo(tamano: int, ruta_logo: Path | None = None) -> Image.Image:
    """Renderiza el logo SVG/PNG de Tracer a RGBA."""
    ruta = ruta_logo if (ruta_logo is not None and ruta_logo.is_file()) else RUTA_LOGO_DEFECTO
    if ruta.is_file():
        if ruta.suffix.lower() != ".svg":
            return Image.open(ruta).convert("RGBA").resize((tamano, tamano), Image.Resampling.LANCZOS)
        try:
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
            from PySide6.QtCore import QBuffer, QIODevice
            from PySide6.QtGui import QImage, QPainter
            from PySide6.QtSvg import QSvgRenderer
            from PySide6.QtWidgets import QApplication

            _ = QApplication.instance() or QApplication([])
            renderer = QSvgRenderer(str(ruta))
            if renderer.isValid():
                qimg = QImage(tamano, tamano, QImage.Format.Format_RGBA8888)
                qimg.fill(0)
                pintor = QPainter(qimg)
                renderer.render(pintor)
                pintor.end()
                buf = QBuffer()
                buf.open(QIODevice.OpenModeFlag.WriteOnly)
                qimg.save(buf, "PNG")
                return Image.open(BytesIO(bytes(buf.data()))).convert("RGBA")
        except Exception:
            pass

    # Respaldo vectorial exacto de tracer_simbolo.svg (viewBox 96×96)
    escala = tamano / 96.0
    img = Image.new("RGBA", (tamano, tamano), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(
        [0, 0, tamano - 1, tamano - 1],
        radius=round(14 * escala),
        fill=(*COLOR_AZUL_MARINO, 255),
    )
    poli = [
        (10, 12), (24, 12), (24, 30), (86, 30), (86, 44),
        (54, 44), (54, 63), (40, 63), (40, 44), (10, 44),
    ]
    d.polygon([(x * escala, y * escala) for x, y in poli], fill=(*COLOR_BLANCO, 255))
    trazo = [(47, 60), (47, 64), (59, 76), (79, 56)]
    d.line(
        [(x * escala, y * escala) for x, y in trazo],
        fill=(*COLOR_AMBAR, 255),
        width=max(2, round(14 * escala)),
        joint="curve",
    )
    return img


def _envolver_texto(
    draw: ImageDraw.ImageDraw,
    texto: str,
    fuente: ImageFont.ImageFont,
    ancho_max: int,
) -> list[str]:
    lineas: list[str] = []
    for parrafo in texto.splitlines():
        palabras = parrafo.split()
        if not palabras:
            lineas.append("")
            continue
        actual = palabras[0]
        for palabra in palabras[1:]:
            prueba = f"{actual} {palabra}"
            caja = draw.textbbox((0, 0), prueba, font=fuente)
            if (caja[2] - caja[0]) <= ancho_max:
                actual = prueba
            else:
                lineas.append(actual)
                actual = palabra
        lineas.append(actual)
    return lineas


def _crear_fondo_degradado(ancho: int, alto: int) -> Image.Image:
    """Degradado vertical sutil en azul marino Tracer con firma superior ámbar."""
    img = Image.new("RGB", (ancho, alto), COLOR_AZUL_MARINO)
    d = ImageDraw.Draw(img)
    for y in range(alto):
        t = y / max(alto - 1, 1)
        r = round(COLOR_AZUL_MARINO[0] * (1 - t) + COLOR_AZUL_OSCURO[0] * t)
        g = round(COLOR_AZUL_MARINO[1] * (1 - t) + COLOR_AZUL_OSCURO[1] * t)
        b = round(COLOR_AZUL_MARINO[2] * (1 - t) + COLOR_AZUL_OSCURO[2] * t)
        d.line([(0, y), (ancho, y)], fill=(r, g, b))
    d.rectangle([0, 0, ancho, max(4, round(alto * 0.0075))], fill=COLOR_AMBAR)
    return img


def _dividir_texto_placa(escena: Escena, es_apertura: bool) -> tuple[str, str]:
    """Separa `texto` en (encabezado, cuerpo) preservando cualquier texto del JSON."""
    if escena.titulo or escena.subtitulo:
        return escena.titulo, escena.subtitulo
    texto = escena.texto.strip()
    if not texto:
        return ("Tracer", "") if es_apertura else ("", "")
    if es_apertura and " · " in texto:
        parte1, parte2 = texto.split(" · ", 1)
        return parte1.strip(), parte2.strip()
    if not es_apertura and ". " in texto:
        parte1, parte2 = texto.split(". ", 1)
        return f"{parte1.strip()}.", parte2.strip()
    if "\n" in texto:
        parte1, parte2 = texto.split("\n", 1)
        return parte1.strip(), parte2.strip()
    return ("", texto) if not es_apertura else (texto, "")


def generar_placa_titulo(
    escena: Escena,
    salida_png: Path,
    ancho: int,
    alto: int,
    base_plan: Path,
) -> None:
    """Genera placa de apertura (con logo) o de cierre según los campos de `escena`."""
    es_cierre = escena.tipo == "cierre" or "cierre" in escena.id.lower()
    es_apertura = not es_cierre
    escala = alto / 1080.0
    img = _crear_fondo_degradado(ancho, alto).convert("RGBA")
    d = ImageDraw.Draw(img)

    encabezado, cuerpo = _dividir_texto_placa(escena, es_apertura=es_apertura)
    ruta_logo = _resolver_ruta(escena.logo, base_plan) if escena.logo else RUTA_LOGO_DEFECTO

    if es_apertura:
        tam_logo = round(144 * escala)
        logo = _renderizar_logo(tam_logo, ruta_logo)
        x_logo = (ancho - logo.width) // 2
        y_logo = round(235 * escala)
        borde = round(6 * escala)
        d.rounded_rectangle(
            [x_logo - borde, y_logo - borde, x_logo + logo.width + borde, y_logo + logo.height + borde],
            radius=round(24 * escala),
            outline=(*COLOR_AMBAR, 185),
            width=max(2, round(3 * escala)),
        )
        img.alpha_composite(logo, (x_logo, y_logo))

        f_marca = _cargar_fuente(round(84 * escala), negrita=True)
        f_lema = _cargar_fuente(round(46 * escala), negrita=False)
        f_pie = _cargar_fuente(round(28 * escala), negrita=False)

        y = round(415 * escala)
        if encabezado:
            for linea in _envolver_texto(d, encabezado, f_marca, round(ancho * 0.8)):
                c = d.textbbox((0, 0), linea, font=f_marca)
                d.text(((ancho - (c[2] - c[0])) // 2, y), linea, font=f_marca, fill=(*COLOR_BLANCO, 255))
                y += round(96 * escala)

        sep_w = round(110 * escala)
        y_sep = y + round(20 * escala)
        d.rounded_rectangle(
            [ancho // 2 - sep_w, y_sep, ancho // 2 + sep_w, y_sep + round(8 * escala)],
            radius=4,
            fill=(*COLOR_AMBAR, 255),
        )

        y_lema = y_sep + round(44 * escala)
        if cuerpo:
            for linea in _envolver_texto(d, cuerpo, f_lema, round(ancho * 0.78)):
                c = d.textbbox((0, 0), linea, font=f_lema)
                d.text(
                    ((ancho - (c[2] - c[0])) // 2, y_lema),
                    linea,
                    font=f_lema,
                    fill=(*COLOR_TEXTO_SUAVE, 255),
                )
                y_lema += round(64 * escala)

        if escena.pie:
            c = d.textbbox((0, 0), escena.pie, font=f_pie)
            d.text(
                ((ancho - (c[2] - c[0])) // 2, round(920 * escala)),
                escena.pie,
                font=f_pie,
                fill=(*COLOR_TEXTO_TENUE, 255),
            )
    else:
        f_sup = _cargar_fuente(round(48 * escala), negrita=False)
        f_ppal = _cargar_fuente(round(56 * escala), negrita=True)
        f_pie = _cargar_fuente(round(30 * escala), negrita=True)

        y = round(310 * escala)
        if encabezado:
            for linea in _envolver_texto(d, encabezado, f_sup, round(ancho * 0.8)):
                c = d.textbbox((0, 0), linea, font=f_sup)
                d.text(
                    ((ancho - (c[2] - c[0])) // 2, y),
                    linea,
                    font=f_sup,
                    fill=(*COLOR_TEXTO_SUAVE, 255),
                )
                y += round(64 * escala)

        sep_w = round(90 * escala)
        y_sep = y + round(24 * escala)
        d.rounded_rectangle(
            [ancho // 2 - sep_w, y_sep, ancho // 2 + sep_w, y_sep + round(7 * escala)],
            radius=4,
            fill=(*COLOR_AMBAR, 255),
        )

        y_cuerpo = y_sep + round(44 * escala)
        if cuerpo:
            for linea in _envolver_texto(d, cuerpo, f_ppal, round(ancho * 0.8)):
                c = d.textbbox((0, 0), linea, font=f_ppal)
                d.text(
                    ((ancho - (c[2] - c[0])) // 2, y_cuerpo),
                    linea,
                    font=f_ppal,
                    fill=(*COLOR_BLANCO, 255),
                )
                y_cuerpo += round(76 * escala)

        logo = _renderizar_logo(round(64 * escala), ruta_logo)
        pie = escena.pie or "Tracer · BIM + IA"
        cp = d.textbbox((0, 0), pie, font=f_pie)
        ancho_bloque = logo.width + round(18 * escala) + (cp[2] - cp[0])
        x_bloque = (ancho - ancho_bloque) // 2
        y_bloque = round(860 * escala)
        img.alpha_composite(logo, (x_bloque, y_bloque))
        d.text(
            (x_bloque + logo.width + round(18 * escala), y_bloque + round(14 * escala)),
            pie,
            font=f_pie,
            fill=(*COLOR_AMBAR, 255),
        )

    img.convert("RGB").save(salida_png)


def generar_placa_faltante(escena: Escena, salida_png: Path, ancho: int, alto: int) -> None:
    """Placa gris limpia con el id de la escena cuando aún falta la toma en disco."""
    escala = alto / 1080.0
    img = Image.new("RGBA", (ancho, alto), (*COLOR_GRIS_FONDO, 255))
    d = ImageDraw.Draw(img)

    mx, my = round(180 * escala), round(220 * escala)
    d.rounded_rectangle(
        [mx, my, ancho - mx, alto - my],
        radius=round(20 * escala),
        fill=(*COLOR_GRIS_PLACA, 255),
        outline=(*COLOR_AMBAR, 220),
        width=max(2, round(4 * escala)),
    )

    f_tag = _cargar_fuente(round(28 * escala), negrita=True)
    f_id = _cargar_fuente(round(58 * escala), negrita=True)
    f_ruta = _cargar_fuente(round(28 * escala), negrita=False)

    tag = "TOMA PENDIENTE"
    ct = d.textbbox((0, 0), tag, font=f_tag)
    d.text(((ancho - (ct[2] - ct[0])) // 2, round(320 * escala)), tag, font=f_tag, fill=(*COLOR_AMBAR, 255))

    cid = d.textbbox((0, 0), escena.id, font=f_id)
    d.text(
        ((ancho - (cid[2] - cid[0])) // 2, round(410 * escala)),
        escena.id,
        font=f_id,
        fill=(*COLOR_BLANCO, 255),
    )

    detalle = escena.archivo or "(sin archivo asignado)"
    y = round(530 * escala)
    for linea in _envolver_texto(d, detalle, f_ruta, ancho - 2 * mx - round(80 * escala)):
        cr = d.textbbox((0, 0), linea, font=f_ruta)
        d.text(
            ((ancho - (cr[2] - cr[0])) // 2, y),
            linea,
            font=f_ruta,
            fill=(*COLOR_TEXTO_SUAVE, 255),
        )
        y += round(44 * escala)

    img.convert("RGB").save(salida_png)


def generar_overlay_datos_ejemplo(
    salida_png: Path,
    ancho: int,
    alto: int,
    texto: str = "Datos de ejemplo",
) -> None:
    """Rótulo permanente pequeño en la esquina superior derecha."""
    escala = alto / 1080.0
    img = Image.new("RGBA", (ancho, alto), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fuente = _cargar_fuente(round(22 * escala), negrita=True)

    caja = d.textbbox((0, 0), texto, font=fuente)
    tw, th = caja[2] - caja[0], caja[3] - caja[1]
    pad_x, pad_y = round(18 * escala), round(10 * escala)
    margen_x, margen_y = round(32 * escala), round(26 * escala)

    x2 = ancho - margen_x
    x1 = x2 - tw - 2 * pad_x
    y1 = margen_y
    y2 = y1 + th + 2 * pad_y

    d.rounded_rectangle(
        [x1, y1, x2, y2],
        radius=round(8 * escala),
        fill=(*COLOR_AZUL_MARINO, 215),
        outline=(*COLOR_AMBAR, 235),
        width=max(1, round(2 * escala)),
    )
    d.text((x1 + pad_x, y1 + pad_y - caja[1]), texto, font=fuente, fill=(*COLOR_BLANCO, 245))
    img.save(salida_png)


def generar_overlay_simulado(salida_png: Path, ancho: int, alto: int, texto: str) -> None:
    """Etiqueta visible en la esquina superior izquierda para escenas simuladas o sintéticas."""
    escala = alto / 1080.0
    img = Image.new("RGBA", (ancho, alto), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fuente = _cargar_fuente(round(23 * escala), negrita=True)

    etiqueta = texto.strip() or "Simulado"
    caja = d.textbbox((0, 0), etiqueta, font=fuente)
    tw, th = caja[2] - caja[0], caja[3] - caja[1]
    pad_x, pad_y = round(20 * escala), round(10 * escala)
    margen_x, margen_y = round(32 * escala), round(26 * escala)

    x1 = margen_x
    y1 = margen_y
    x2 = x1 + tw + 2 * pad_x
    y2 = y1 + th + 2 * pad_y

    d.rounded_rectangle(
        [x1, y1, x2, y2],
        radius=round(8 * escala),
        fill=(*COLOR_AMBAR, 238),
        outline=(*COLOR_AZUL_MARINO, 220),
        width=max(1, round(2 * escala)),
    )
    d.text((x1 + pad_x, y1 + pad_y - caja[1]), etiqueta, font=fuente, fill=(*COLOR_AZUL_MARINO, 255))
    img.save(salida_png)


def generar_overlay_subtitulo(texto: str, salida_png: Path, ancho: int, alto: int) -> None:
    """Banda de subtítulo en español legible con paleta Tracer (#13233A + acento #E8A33D)."""
    escala = alto / 1080.0
    img = Image.new("RGBA", (ancho, alto), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    fuente = _cargar_fuente(round(36 * escala), negrita=True)

    lineas = _envolver_texto(d, texto, fuente, round(ancho * 0.77))
    alturas = []
    anchos = []
    for linea in lineas:
        c = d.textbbox((0, 0), linea, font=fuente)
        anchos.append(c[2] - c[0])
        alturas.append(c[3] - c[1])

    interlineado = round(12 * escala)
    alto_texto = sum(alturas) + interlineado * max(len(lineas) - 1, 0)
    ancho_texto = max(anchos) if anchos else 0

    pad_x, pad_y = round(34 * escala), round(20 * escala)
    barra_ambar = max(4, round(8 * escala))
    ancho_caja = ancho_texto + 2 * pad_x + barra_ambar
    alto_caja = alto_texto + 2 * pad_y

    x1 = (ancho - ancho_caja) // 2
    y2 = alto - round(44 * escala)
    y1 = y2 - alto_caja
    x2 = x1 + ancho_caja

    d.rounded_rectangle(
        [x1, y1, x2, y2],
        radius=round(12 * escala),
        fill=(*COLOR_AZUL_MARINO, 226),
        outline=(255, 255, 255, 45),
        width=1,
    )
    d.rounded_rectangle(
        [x1, y1, x1 + barra_ambar, y2],
        radius=round(4 * escala),
        fill=(*COLOR_AMBAR, 255),
    )

    y_actual = y1 + pad_y
    for linea, a_l, h_l in zip(lineas, anchos, alturas):
        c = d.textbbox((0, 0), linea, font=fuente)
        x_texto = x1 + barra_ambar + (ancho_caja - barra_ambar - a_l) // 2
        d.text((x_texto, y_actual - c[1]), linea, font=fuente, fill=(*COLOR_BLANCO, 255))
        y_actual += h_l + interlineado

    img.save(salida_png)


def _ejecutar(cmd: list[str]) -> str:
    resultado = subprocess.run(cmd, capture_output=True, text=True)
    if resultado.returncode != 0:
        raise RuntimeError(
            f"Falló comando ({resultado.returncode}): {' '.join(cmd)}\n{resultado.stderr[-1500:]}"
        )
    return resultado.stdout


def inspeccionar_video(ruta: Path) -> dict[str, Any]:
    """Obtiene resolución, códec, duración y tamaño en MB con ffprobe."""
    salida = _ejecutar(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,codec_name,r_frame_rate",
            "-show_entries",
            "format=duration,size",
            "-of",
            "json",
            str(ruta),
        ]
    )
    datos = json.loads(salida)
    stream = datos["streams"][0]
    fmt = datos["format"]
    return {
        "ancho": int(stream["width"]),
        "alto": int(stream["height"]),
        "codec": stream["codec_name"],
        "duracion": float(fmt["duration"]),
        "tamano_mb": int(fmt["size"]) / (1024 * 1024),
    }


def _construir_segmento_imagen(
    imagen_png: Path,
    duracion: float,
    fps: int,
    salida_mp4: Path,
    fade_in: float = 0.35,
    fade_out: float = 0.35,
) -> None:
    filtros = [f"fps={fps}", "format=yuv420p"]
    if fade_in > 0:
        filtros.append(f"fade=t=in:st=0:d={fade_in:.3f}")
    if fade_out > 0 and duracion > fade_out:
        filtros.append(f"fade=t=out:st={duracion - fade_out:.3f}:d={fade_out:.3f}")

    _ejecutar(
        [
            "ffmpeg",
            "-y",
            "-loop",
            "1",
            "-i",
            str(imagen_png),
            "-t",
            f"{duracion:.3f}",
            "-vf",
            ",".join(filtros),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-an",
            str(salida_mp4),
        ]
    )


def _construir_segmento_toma(
    escena: Escena,
    ruta_clip: Path,
    ancho: int,
    alto: int,
    fps: int,
    overlay_badge: Path | None,
    overlay_simulado: Path | None,
    overlays_sub: list[tuple[Subtitulo, Path]],
    salida_mp4: Path,
) -> float:
    """Recorta, reencuadra, aplica velocidad y compone badge, etiqueta simulado y subtítulos."""
    info = inspeccionar_video(ruta_clip)
    velocidad = max(0.25, float(escena.velocidad))

    inicio = max(0.0, min(float(escena.inicio), max(0.0, info["duracion"] - 0.1)))
    disponible = max(0.1, info["duracion"] - inicio)
    if escena.fin is not None:
        duracion_origen = max(0.1, min(float(escena.fin) - inicio, disponible))
        duracion_salida = float(escena.duracion) if escena.duracion is not None else duracion_origen / velocidad
    elif escena.duracion is not None:
        duracion_salida = float(escena.duracion)
        duracion_origen = min(disponible, duracion_salida * velocidad)
    else:
        duracion_origen = disponible
        duracion_salida = duracion_origen / velocidad

    if escena.ajuste == "cubrir":
        escala = (
            f"scale={ancho}:{alto}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={ancho}:{alto}"
        )
    else:
        escala = (
            f"scale={ancho}:{alto}:force_original_aspect_ratio=decrease:flags=lanczos,"
            f"pad={ancho}:{alto}:(ow-iw)/2:(oh-ih)/2:color=#13233A"
        )

    cadena_base = [
        f"setpts=(PTS-STARTPTS)/{velocidad:.6f}",
        escala,
        f"fps={fps}",
        "setsar=1",
    ]
    # Si la toma es ligeramente más corta que duracion_salida, congela el último cuadro limpiamente
    faltante = duracion_salida - (duracion_origen / velocidad)
    if faltante > 0.05:
        cadena_base.append(f"tpad=stop_mode=clone:stop_duration={faltante + 0.2:.3f}")

    filtros = [f"[0:v]{','.join(cadena_base)}[v0]"]
    actual = "v0"

    entradas: list[str] = [
        "-ss",
        f"{inicio:.3f}",
        "-t",
        f"{duracion_origen:.3f}",
        "-i",
        str(ruta_clip),
    ]
    idx_entrada = 1

    if overlay_badge is not None and escena.mostrar_datos_ejemplo:
        entradas.extend(["-i", str(overlay_badge)])
        siguiente = f"v{idx_entrada}"
        filtros.append(f"[{actual}][{idx_entrada}:v]overlay=0:0:shortest=0[{siguiente}]")
        actual = siguiente
        idx_entrada += 1

    if overlay_simulado is not None:
        entradas.extend(["-i", str(overlay_simulado)])
        siguiente = f"v{idx_entrada}"
        filtros.append(f"[{actual}][{idx_entrada}:v]overlay=0:0:shortest=0[{siguiente}]")
        actual = siguiente
        idx_entrada += 1

    for sub, png_sub in overlays_sub:
        entradas.extend(["-i", str(png_sub)])
        siguiente = f"v{idx_entrada}"
        filtros.append(
            f"[{actual}][{idx_entrada}:v]"
            f"overlay=0:0:enable='between(t,{sub.desde:.3f},{sub.hasta:.3f})'[{siguiente}]"
        )
        actual = siguiente
        idx_entrada += 1

    filtros.append(f"[{actual}]format=yuv420p[vout]")

    cmd = [
        "ffmpeg",
        "-y",
        *entradas,
        "-filter_complex",
        ";".join(filtros),
        "-map",
        "[vout]",
        "-t",
        f"{duracion_salida:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-an",
        str(salida_mp4),
    ]
    _ejecutar(cmd)
    return inspeccionar_video(salida_mp4)["duracion"]


def _concatenar_con_transiciones(
    segmentos: list[tuple[Path, float]],
    salida_mp4: Path,
    transicion: float = 0.35,
    audio: Path | None = None,
    crf: int = 20,
    maxrate_kbps: int | None = None,
) -> None:
    if not segmentos:
        raise ValueError("No hay escenas para montar.")

    entradas: list[str] = []
    for ruta, _ in segmentos:
        entradas.extend(["-i", str(ruta)])

    if audio is not None:
        entradas.extend(["-i", str(audio)])
        idx_audio = len(segmentos)
    else:
        idx_audio = None

    if len(segmentos) == 1:
        mapa_video = "0:v"
        filtro_complejo = None
    else:
        filtros: list[str] = []
        actual = "[0:v]"
        acumulado = segmentos[0][1]
        for i in range(1, len(segmentos)):
            dur_sig = segmentos[i][1]
            d = min(transicion, max(0.0, acumulado - 0.1), max(0.0, dur_sig - 0.1))
            etiqueta_out = f"[vx{i}]"
            if d > 0.05:
                offset = max(0.0, acumulado - d)
                filtros.append(
                    f"{actual}[{i}:v]xfade=transition=fade:duration={d:.3f}:offset={offset:.3f}{etiqueta_out}"
                )
                acumulado = offset + dur_sig
            else:
                filtros.append(f"{actual}[{i}:v]concat=n=2:v=1:a=0{etiqueta_out}")
                acumulado += dur_sig
            actual = etiqueta_out
        filtros.append(f"{actual}format=yuv420p[vfinal]")
        filtro_complejo = ";".join(filtros)
        mapa_video = "[vfinal]"

    cmd = ["ffmpeg", "-y", *entradas]
    if filtro_complejo is not None:
        cmd.extend(["-filter_complex", filtro_complejo])

    cmd.extend(["-map", mapa_video])
    if idx_audio is not None:
        cmd.extend(["-map", f"{idx_audio}:a:0", "-c:a", "aac", "-b:a", "128k", "-shortest"])
    else:
        cmd.append("-an")

    cmd.extend(["-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p"])
    if maxrate_kbps is not None:
        cmd.extend(["-maxrate", f"{maxrate_kbps}k", "-bufsize", f"{maxrate_kbps * 2}k"])
    cmd.extend(["-movflags", "+faststart", str(salida_mp4)])
    _ejecutar(cmd)


def cargar_plan(ruta_plan: Path) -> tuple[dict[str, Any], list[Escena]]:
    """Carga `video/escenas.json` (contrato compartido con `video/grabar.py`)."""
    datos = json.loads(ruta_plan.read_text(encoding="utf-8"))
    escenas: list[Escena] = []
    for item in datos.get("escenas", []):
        subs = tuple(
            Subtitulo(
                desde=float(s.get("desde", s.get("inicio", 0.0))),
                hasta=float(s.get("hasta", s.get("fin", 0.0))),
                texto=str(s["texto"]),
            )
            for s in item.get("subtitulos", [])
        )
        tipo = str(item.get("tipo", "toma")).strip().lower()
        escenas.append(
            Escena(
                id=str(item["id"]),
                tipo=tipo,
                duracion=float(item["duracion"]) if item.get("duracion") is not None else None,
                archivo=item.get("archivo"),
                inicio=float(item.get("inicio", 0.0)),
                fin=float(item["fin"]) if item.get("fin") is not None else None,
                velocidad=float(item.get("velocidad", 1.0)),
                ajuste=str(item.get("ajuste", "contener")),
                texto=str(item.get("texto", "")),
                titulo=str(item.get("titulo", "")),
                subtitulo=str(item.get("subtitulo", "")),
                pie=str(item.get("pie", "")),
                logo=item.get("logo"),
                simulado=bool(item.get("simulado", False)),
                etiqueta=str(item.get("etiqueta", "")),
                mostrar_datos_ejemplo=bool(
                    item.get("mostrar_datos_ejemplo", tipo in {"toma", "clip"})
                ),
                subtitulos=subs,
            )
        )
    return datos, escenas


def exportar_srt(escenas_tiempos: list[tuple[Escena, float]], salida_srt: Path) -> None:
    """Exporta un archivo .srt UTF-8 sincronizado con los subtítulos del montaje."""

    def _fmt(seg: float) -> str:
        ms_total = max(0, round(seg * 1000))
        h, resto = divmod(ms_total, 3_600_000)
        m, resto = divmod(resto, 60_000)
        s, ms = divmod(resto, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    bloques: list[str] = []
    indice = 1
    for escena, offset in escenas_tiempos:
        for sub in escena.subtitulos:
            bloques.append(
                f"{indice}\n{_fmt(offset + sub.desde)} --> {_fmt(offset + sub.hasta)}\n{sub.texto}\n"
            )
            indice += 1
    salida_srt.parent.mkdir(parents=True, exist_ok=True)
    salida_srt.write_text("\n".join(bloques), encoding="utf-8")


def montar_video(
    ruta_plan: Path,
    salida_mp4: Path,
    audio: Path | None = None,
    estricto: bool = False,
    ruta_srt: Path | None = None,
) -> dict[str, Any]:
    """Ejecuta el pipeline completo y devuelve las métricas verificadas con ffprobe."""
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        raise RuntimeError("No se encontró ffmpeg/ffprobe en el PATH.")

    meta, escenas = cargar_plan(ruta_plan)
    resolucion = meta.get("resolucion", [1920, 1080])
    ancho, alto = int(resolucion[0]), int(resolucion[1])
    fps = int(meta.get("fps", 30))
    transicion = float(meta.get("transicion_s", 0.35))
    rotulo_permanente = str(
        meta.get("rotulo_permanente", meta.get("rotulo_datos", "Datos de ejemplo"))
    ).strip()
    base_plan = ruta_plan.resolve().parent

    salida_mp4.parent.mkdir(parents=True, exist_ok=True)
    faltantes: list[str] = []

    with tempfile.TemporaryDirectory(prefix="tracer_video_") as tmp:
        carpeta_tmp = Path(tmp)
        badge_png: Path | None = None
        if rotulo_permanente:
            badge_png = carpeta_tmp / "badge_datos_ejemplo.png"
            generar_overlay_datos_ejemplo(badge_png, ancho, alto, texto=rotulo_permanente)

        segmentos: list[tuple[Path, float]] = []
        escenas_con_offset: list[tuple[Escena, float]] = []
        offset_actual = 0.0

        for idx, escena in enumerate(escenas):
            seg_mp4 = carpeta_tmp / f"seg_{idx:02d}_{escena.id}.mp4"
            overlays_sub: list[tuple[Subtitulo, Path]] = []
            for j, sub in enumerate(escena.subtitulos):
                sub_png = carpeta_tmp / f"sub_{idx:02d}_{j:02d}.png"
                generar_overlay_subtitulo(sub.texto, sub_png, ancho, alto)
                overlays_sub.append((sub, sub_png))

            overlay_simulado: Path | None = None
            if escena.simulado or escena.etiqueta.strip():
                texto_sim = escena.etiqueta.strip() or "Simulado"
                overlay_simulado = carpeta_tmp / f"sim_{idx:02d}.png"
                generar_overlay_simulado(overlay_simulado, ancho, alto, texto_sim)

            if escena.tipo in {"titulo", "cierre"}:
                dur = float(escena.duracion or 5.0)
                placa = carpeta_tmp / f"placa_{idx:02d}.png"
                generar_placa_titulo(escena, placa, ancho, alto, base_plan)
                es_final = idx == len(escenas) - 1
                _construir_segmento_imagen(
                    placa,
                    dur,
                    fps,
                    seg_mp4,
                    fade_in=0.4 if idx == 0 else 0.2,
                    fade_out=0.5 if es_final else 0.2,
                )
                dur_real = dur
            elif escena.tipo in {"toma", "clip"}:
                ruta_clip = _resolver_ruta(escena.archivo, base_plan) if escena.archivo else None
                if ruta_clip is not None and ruta_clip.is_file():
                    dur_real = _construir_segmento_toma(
                        escena,
                        ruta_clip,
                        ancho,
                        alto,
                        fps,
                        badge_png,
                        overlay_simulado,
                        overlays_sub,
                        seg_mp4,
                    )
                elif not estricto:
                    faltantes.append(escena.id)
                    dur = float(escena.duracion or 10.0)
                    placa = carpeta_tmp / f"placeholder_{idx:02d}.png"
                    generar_placa_faltante(escena, placa, ancho, alto)
                    tmp_clip = carpeta_tmp / f"placeholder_clip_{idx:02d}.mp4"
                    _construir_segmento_imagen(placa, dur, fps, tmp_clip, fade_in=0.0, fade_out=0.0)
                    escena_ph = Escena(
                        id=escena.id,
                        tipo="toma",
                        duracion=dur,
                        archivo=str(tmp_clip),
                        simulado=escena.simulado,
                        etiqueta=escena.etiqueta,
                        mostrar_datos_ejemplo=escena.mostrar_datos_ejemplo,
                        subtitulos=escena.subtitulos,
                    )
                    dur_real = _construir_segmento_toma(
                        escena_ph,
                        tmp_clip,
                        ancho,
                        alto,
                        fps,
                        badge_png,
                        overlay_simulado,
                        overlays_sub,
                        seg_mp4,
                    )
                else:
                    raise FileNotFoundError(
                        f"Falta la toma de la escena '{escena.id}': {escena.archivo}"
                    )
            else:
                raise ValueError(f"Tipo de escena desconocido: '{escena.tipo}'.")

            escenas_con_offset.append((escena, offset_actual))
            segmentos.append((seg_mp4, dur_real))
            offset_actual = max(0.0, offset_actual + dur_real - transicion)

        _concatenar_con_transiciones(
            segmentos, salida_mp4, transicion=transicion, audio=audio, crf=20
        )
        info = inspeccionar_video(salida_mp4)

        if info["tamano_mb"] >= 95.0:
            bitrate_objetivo = max(1500, int((85.0 * 8 * 1024) / max(info["duracion"], 1.0)))
            _concatenar_con_transiciones(
                segmentos,
                salida_mp4,
                transicion=transicion,
                audio=audio,
                crf=24,
                maxrate_kbps=bitrate_objetivo,
            )
            info = inspeccionar_video(salida_mp4)

        if ruta_srt is not None:
            exportar_srt(escenas_con_offset, ruta_srt)

    info["faltantes"] = faltantes
    return info


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Edición y montaje del video de demostración de Tracer.")
    parser.add_argument("--plan", type=Path, default=PLAN_POR_DEFECTO, help="Ruta a escenas.json.")
    parser.add_argument("--salida", type=Path, default=SALIDA_POR_DEFECTO, help="Archivo MP4 de salida.")
    parser.add_argument("--audio", type=Path, default=None, help="Voz en off opcional (WAV/MP3/M4A).")
    parser.add_argument(
        "--estricto",
        action="store_true",
        help="Falla si falta alguna toma en lugar de sustituirla con una placa gris.",
    )
    parser.add_argument("--srt", type=Path, default=None, help="Exporta subtítulos sincronizados en .srt.")
    args = parser.parse_args(argv)

    info = montar_video(
        ruta_plan=args.plan,
        salida_mp4=args.salida,
        audio=args.audio,
        estricto=args.estricto,
        ruta_srt=args.srt,
    )
    print(
        f"Exportado: {args.salida} · {info['ancho']}×{info['alto']} · {info['codec']} · "
        f"{info['duracion']:.1f} s · {info['tamano_mb']:.2f} MB"
    )
    if info["faltantes"]:
        print(f"AVISO: tomas sustituidas con placa gris: {', '.join(info['faltantes'])}")
    if not (DURACION_MIN_S <= info["duracion"] <= DURACION_MAX_S):
        print(
            f"AVISO: la duración ({info['duracion']:.1f} s) está fuera del objetivo "
            f"{DURACION_MIN_S:.0f}–{DURACION_MAX_S:.0f} s."
        )
    if info["tamano_mb"] >= MAX_MB:
        print(f"ERROR: el archivo excede {MAX_MB:.0f} MB ({info['tamano_mb']:.2f} MB).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
