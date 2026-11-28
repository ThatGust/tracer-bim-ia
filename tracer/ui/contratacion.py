"""Diálogo de contratación de albañilería del Desafío 3."""
import json
from decimal import Decimal
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QTabWidget, QVBoxLayout, QWidget

from tracer.ui.calculo_contratacion import (
    LADRILLOS_POR_M2, base_del_apu, calcular_profesional, calcular_proveedor, cantidad_ladrillos,
    preseleccionar,
)
from tracer.ui.componentes import ESTILO, crear_tabla, etiqueta, mostrar_variacion, poner_fila


VIOLETA = "#5B21B6"
CONFIRMADO = "#0F766E"
PARTIDA_DESAFIO = "ARQ-001"
PARTIDA_DEMO = "05.01.01"
RECURSO = Path(__file__).with_name("recursos") / "contratacion_ejemplo.json"


def soles(monto):
    return f"S/ {monto:,.2f}"


def ajustar_alto_tabla(tabla):
    tabla.ensurePolished()
    alto = tabla.horizontalHeader().sizeHint().height() + tabla.verticalHeader().length()
    tabla.setFixedHeight(alto + tabla.horizontalScrollBar().sizeHint().height() + 2 * tabla.frameWidth())


class MapaProveedores(QWidget):
    def __init__(self, obra, proveedores):
        super().__init__()
        self.obra = obra
        self.proveedores = proveedores
        self.setMinimumHeight(175)
        self.setAccessibleName("Mapa esquemático de proveedores")
        self.setAccessibleDescription(
            f"Obra en {obra['distrito']}. " + ". ".join(
                f"{p['nombre']} en {p['distrito']}, a {p['distancia_km']:.2f} km" for p in proveedores
            )
        )

    def paintEvent(self, _evento):
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.fillRect(self.rect(), QColor("#F4F6F9"))
        lugares = [self.obra, *self.proveedores]
        oeste = min(p["longitud"] for p in lugares)
        este = max(p["longitud"] for p in lugares)
        sur = min(p["latitud"] for p in lugares)
        norte = max(p["latitud"] for p in lugares)
        ancho = max(0, min(self.width() - 340, 530))
        margen = (self.width() - ancho) / 2

        def punto(lugar):
            x = float((lugar["longitud"] - oeste) / (este - oeste))
            y = float((norte - lugar["latitud"]) / (norte - sur))
            return QPointF(margen + x * ancho, 22 + y * (self.height() - 44))

        origen = punto(self.obra)
        pintor.setPen(QPen(QColor("#8292A7"), 1, Qt.PenStyle.DashLine))
        for proveedor in self.proveedores:
            pintor.drawLine(origen, punto(proveedor))
        pintor.setPen(QColor("#13233A"))
        pintor.setBrush(QColor("#13233A"))
        for proveedor in self.proveedores:
            posicion = punto(proveedor)
            pintor.drawEllipse(posicion, 4, 4)
            nombre = f"{proveedor['nombre']} · {proveedor['distancia_km']:.2f} km"
            x = -9 - pintor.fontMetrics().horizontalAdvance(nombre) if posicion.x() < origen.x() else 9
            pintor.drawText(posicion + QPointF(x, -7), nombre)
        pintor.drawRect(QRectF(origen.x() - 4, origen.y() - 4, 8, 8))
        fuente = pintor.font()
        fuente.setBold(True)
        pintor.setFont(fuente)
        nombre = f"Obra · {self.obra['distrito']}"
        posicion = origen + QPointF(9, -8)
        fondo = QRectF(pintor.fontMetrics().boundingRect(nombre)).translated(posicion)
        pintor.fillRect(fondo.adjusted(-2, -1, 2, 1), QColor("#F4F6F9"))
        pintor.drawText(posicion, nombre)
        pintor.end()


class DialogoContratacion(QDialog):
    def __init__(self, motor, version, padre=None):
        super().__init__(padre)
        self.version = version
        self.confirmados_profesionales = ()
        self.proveedor_confirmado = None
        self.resultados_profesionales = []
        self.resultados_proveedores = []
        self.preseleccion = []
        self.ladrillos = None
        self.setWindowTitle("Tracer · Contratación")
        self.setStyleSheet(ESTILO + """
            QTabWidget::pane { background: white; border: 1px solid #D7DFE9; }
            QTabBar::tab { padding: 8px 16px; background: #E7ECF2; color: #4A5A70; }
            QTabBar::tab:selected { background: white; color: #13233A; font-weight: 700; }
            QTabBar::tab:focus { border: 1px solid #13233A; }
        """)
        self.resize(1080, 620)
        datos = json.loads(RECURSO.read_text(encoding="utf-8"), parse_float=Decimal)
        disposicion = QVBoxLayout(self)
        disposicion.setContentsMargins(16, 14, 16, 14)
        disposicion.setSpacing(8)
        titulo = etiqueta("Contratación", "titulo")
        titulo.setFont(QFont("Space Grotesk"))
        disposicion.addWidget(titulo)
        disposicion.addWidget(etiqueta(datos["rotulo"], "ejemplo"))
        partidas = {p.item: p for p in motor.presupuesto(version).partidas}
        self.partida = partidas.get(PARTIDA_DESAFIO) or partidas.get(PARTIDA_DEMO)
        self.pestanas = QTabWidget()
        disposicion.addWidget(self.pestanas, 1)
        profesionales = self._pestana("Profesionales")
        proveedores = self._pestana("Proveedores")
        if self.partida is None:
            for panel in (profesionales, proveedores):
                panel.addWidget(etiqueta("Esta versión no contiene una partida de muro de ladrillo."))
                panel.addStretch()
            return

        partida = self.partida
        resumen = etiqueta(
            f"{partida.item}  ·  {partida.descripcion}  ·  v{version}  ·  {partida.metrado:,.2f} {partida.unidad}"
        )
        resumen.setWordWrap(True)
        disposicion.insertWidget(2, resumen)
        apu = motor.apu(partida.item)
        desglose_demo = datos["apu_demo"] if partida.item == PARTIDA_DEMO and not apu.insumos else None
        self._mostrar_profesionales(profesionales, datos["profesionales"], apu, desglose_demo)
        self._mostrar_proveedores(proveedores, datos["proveedores"], datos["obra"])

    def _pestana(self, nombre):
        pagina = QWidget()
        distribucion = QVBoxLayout(pagina)
        distribucion.setContentsMargins(12, 12, 12, 12)
        distribucion.setSpacing(8)
        self.pestanas.addTab(pagina, nombre)
        return distribucion

    def _mostrar_profesionales(self, panel, maestros, apu, desglose_demo):
        if not apu.insumos and desglose_demo is None:
            panel.addWidget(etiqueta("Esta partida no tiene un APU desglosado para recalcular la mano de obra."))
            panel.addStretch()
            return

        base, fraccion_mo = base_del_apu(apu, desglose_demo)
        self.resultados_profesionales = [calcular_profesional(m, self.partida, base, fraccion_mo) for m in maestros]
        self.preseleccion = preseleccionar(self.resultados_profesionales)
        fuente = "Desglose de ejemplo" if desglose_demo else apu.fuente.partition(" · ")[0]
        resumen = etiqueta(
            f"Catálogo por m²  {soles(self.partida.precio_unitario)}  ·  Total  {soles(self.partida.parcial)}\n"
            f"{fuente}  ·  Insumos fijos {soles(base)} por m²  ·  Herramientas al {fraccion_mo:.2%} de la mano de obra",
            "secundario",
        )
        resumen.setWordWrap(True)
        resumen.setToolTip(fuente if desglose_demo else apu.fuente)
        panel.addWidget(resumen)

        self.tabla_profesionales = crear_tabla((
            "Maestro", "Distrito", "Operario\nS/ por hh", "Peón\nS/ por hh", "Rend.\nm²/día",
            "Obras\nTracer", "MO\nS/ por m²", "P.U.\nS/ por m²", "Total\nS/", "Δ catálogo\nS/",
        ), 1)
        self.tabla_profesionales.setAccessibleName("Costos por maestro de obra")
        self.tabla_profesionales.horizontalHeaderItem(5).setToolTip("Número de obras medidas con Tracer")
        self.tabla_profesionales.setRowCount(len(maestros))
        for fila, maestro in enumerate(self.resultados_profesionales):
            propuesto = maestro in self.preseleccion
            poner_fila(self.tabla_profesionales, fila, (
                f"✦ {maestro['nombre']}" if propuesto else maestro["nombre"], maestro["distrito"],
                f"{maestro['operario_hh']:.2f}", f"{maestro['peon_hh']:.2f}", maestro["rendimiento"],
                maestro["obras_tracer"], f"{maestro['mano_obra']:.2f}", f"{maestro['precio_unitario']:.2f}",
                f"{maestro['total']:,.2f}", "",
            ), numericas=range(2, 10))
            mostrar_variacion(self.tabla_profesionales.item(fila, 9), maestro["diferencia"])
            if propuesto:
                nombre = self.tabla_profesionales.item(fila, 0)
                nombre.setForeground(QColor(VIOLETA))
                nombre.setToolTip("✦ Preseleccionado por rendimiento verificado de ejemplo")
            self.tabla_profesionales.item(fila, 6).setToolTip(
                f"{maestro['hh_m2']:.4f} hh/m² por trabajador · herramientas {soles(maestro['herramientas'])} por m²"
            )
        panel.addWidget(self.tabla_profesionales)
        ajustar_alto_tabla(self.tabla_profesionales)
        if len(self.preseleccion) == 3:
            menor, mediano, mayor = self.preseleccion
            explicacion = (
                f"Entre los rendimientos verificados de ejemplo, {menor['nombre']} tiene el menor costo "
                f"({soles(menor['total'])}), {mediano['nombre']} el costo mediano ({soles(mediano['total'])}) "
                f"y {mayor['nombre']} el mayor ({soles(mayor['total'])})."
            )
        else:
            explicacion = "Se priorizan las opciones con obras medidas con Tracer."
        self.estado_profesionales, self.boton_confirmar_profesionales = self._accion(
            panel, "✦ Preselección (IA)", explicacion, self.confirmar_profesionales,
        )
        self.boton_confirmar_profesionales.setEnabled(bool(self.preseleccion))
        panel.addStretch()

    def _mostrar_proveedores(self, panel, datos, obra):
        self.ladrillos = cantidad_ladrillos(self.partida.metrado)
        self.resultados_proveedores = sorted(
            (calcular_proveedor(p, obra, self.ladrillos) for p in datos), key=lambda p: p["total"],
        )
        resumen = etiqueta(
            f"Ladrillo King Kong  ·  {LADRILLOS_POR_M2} und/m²  ·  {self.ladrillos:,.0f} und a comprar  ·  "
            f"Destino en {obra['distrito']}", "secundario",
        )
        resumen.setWordWrap(True)
        resumen.setToolTip(obra["fuente"])
        panel.addWidget(resumen)
        self.tabla_proveedores = crear_tabla((
            "Proveedor", "Distrito", "S/ por\nmillar", "Flete\nS/ por km", "Cap.\nund/viaje", "Dist.\nkm",
            "Viajes", "Flete\nS/", "Puesto en obra\nS/", "Plazo\ndías",
        ), 1)
        self.tabla_proveedores.setAccessibleName("Cotizaciones de ladrillo King Kong")
        self.tabla_proveedores.setRowCount(len(datos))
        for fila, proveedor in enumerate(self.resultados_proveedores):
            poner_fila(self.tabla_proveedores, fila, (
                proveedor["nombre"], proveedor["distrito"], f"{proveedor['precio_millar']:,.2f}",
                f"{proveedor['flete_km']:.2f}", f"{proveedor['capacidad']:,}", f"{proveedor['distancia_km']:.2f}",
                proveedor["viajes"], f"{proveedor['flete']:,.2f}", f"{proveedor['total']:,.2f}", proveedor["plazo_dias"],
            ), numericas=range(2, 10))
            self.tabla_proveedores.item(fila, 8).setToolTip(f"Ladrillos {soles(proveedor['material'])}")
        panel.addWidget(self.tabla_proveedores)
        ajustar_alto_tabla(self.tabla_proveedores)

        panel.addWidget(etiqueta("Mapa esquemático · distancias en línea recta a 0.01 km", "secundario"))
        self.mapa = MapaProveedores(obra, self.resultados_proveedores)
        panel.addWidget(self.mapa, 1)
        recomendado = self.resultados_proveedores[0]
        self.estado_proveedor, self.boton_confirmar_proveedor = self._accion(
            panel, "✦ Recomendación (IA)",
            f"{recomendado['nombre']} en {recomendado['distrito']} ofrece el menor costo puesto en obra "
            f"({soles(recomendado['total'])}), con {soles(recomendado['flete'])} de flete "
            f"y {recomendado['plazo_dias']} d de plazo de ejemplo.",
            self.confirmar_proveedor,
        )
        self.boton_confirmar_proveedor.setEnabled(self.ladrillos > 0)

    def _accion(self, panel, titulo, texto, confirmar):
        fila = QHBoxLayout()
        descripcion = QVBoxLayout()
        descripcion.setSpacing(3)
        estado = etiqueta(titulo)
        estado.setStyleSheet(f"color: {VIOLETA}; font-weight: 700;")
        descripcion.addWidget(estado)
        mensaje = etiqueta(texto)
        mensaje.setWordWrap(True)
        descripcion.addWidget(mensaje)
        fila.addLayout(descripcion, 1)
        boton = QPushButton("✓ Confirmar selección")
        boton.setAutoDefault(False)
        boton.setStyleSheet(f"QPushButton:enabled {{ color: {CONFIRMADO}; font-weight: 700; }}")
        boton.clicked.connect(confirmar)
        fila.addWidget(boton)
        panel.addLayout(fila)
        return estado, boton

    def confirmar_profesionales(self):
        if self.preseleccion:
            self.confirmados_profesionales = tuple(m["nombre"] for m in self.preseleccion)
            self.estado_profesionales.setText("✓ Profesionales confirmados")
            self.estado_profesionales.setStyleSheet(f"color: {CONFIRMADO}; font-weight: 700;")
            for fila, maestro in enumerate(self.resultados_profesionales):
                if maestro["nombre"] in self.confirmados_profesionales:
                    celda = self.tabla_profesionales.item(fila, 0)
                    celda.setText(f"✓ {maestro['nombre']}")
                    celda.setForeground(QColor(CONFIRMADO))
                    celda.setToolTip("✓ Profesional confirmado")
            self.boton_confirmar_profesionales.setEnabled(False)

    def confirmar_proveedor(self):
        if self.resultados_proveedores and self.ladrillos > 0:
            self.proveedor_confirmado = self.resultados_proveedores[0]["nombre"]
            self.estado_proveedor.setText(f"✓ {self.proveedor_confirmado} confirmado")
            self.estado_proveedor.setStyleSheet(f"color: {CONFIRMADO}; font-weight: 700;")
            self.boton_confirmar_proveedor.setEnabled(False)
