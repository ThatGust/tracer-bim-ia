"""Sustento de una partida desde el importe hasta el elemento IFC."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout

from tracer.ui.componentes import crear_tabla, etiqueta, formato_variacion, poner_fila


class Trazabilidad(QDialog):
    def __init__(self, motor, partida, version, diferencia, encuadrar, parent):
        super().__init__(parent)
        self.motor = motor
        self.partida = partida
        self.encuadrar = encuadrar
        self.guid = None
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("Tracer · Trazabilidad de partida")
        self.resize(1080, 660)
        panel = QVBoxLayout(self)
        panel.addWidget(etiqueta("DESAFÍO 3 · DATOS OFICIALES" if hasattr(motor, "registros") else "DATOS DE EJEMPLO", "ejemplo"))
        titulo = etiqueta(f"{partida.item} · {partida.descripcion}", "titulo")
        titulo.setWordWrap(True)
        panel.addWidget(titulo)
        resumen = QHBoxLayout()
        resumen.addWidget(etiqueta(
            f"Monto v{version} · S/ {partida.parcial:,.2f}   |   Metrado · {partida.metrado:,.2f} {partida.unidad}"
        ))
        texto, color = formato_variacion(diferencia.variacion if diferencia else 0)
        self.variacion = etiqueta(f"Δ vs contrato (S/) · {texto}")
        self.variacion.setStyleSheet(f"color: {color}; font-weight: 700;")
        resumen.addStretch()
        resumen.addWidget(self.variacion)
        panel.addLayout(resumen)

        apu = motor.apu(partida.item)
        self.precio = etiqueta(
            f"Análisis de precio unitario · S/ {apu.precio_unitario:,.2f} / {apu.unidad}", "titulo"
        )
        panel.addWidget(self.precio)
        fuente = etiqueta(f"Fuente del APU · {apu.fuente}", "secundario")
        fuente.setWordWrap(True)
        panel.addWidget(fuente)
        self.insumos = crear_tabla(
            ("Código", "Insumo", "Und.", "Tipo", "Cantidad", "Precio (S/)", "Parcial (S/)", "Fuente"),
            expandir=7,
        )
        self.insumos.setAccessibleName("Insumos y fuentes del análisis de precio unitario")
        self.insumos.setRowCount(len(apu.insumos))
        for fila, insumo in enumerate(apu.insumos):
            poner_fila(self.insumos, fila, (
                insumo.codigo, insumo.descripcion, insumo.unidad, insumo.tipo.replace("_", " ").capitalize(),
                f"{insumo.cantidad:,.4f}", f"{insumo.precio:,.2f}", f"{insumo.parcial:,.2f}", insumo.fuente,
            ), numericas=(4, 5, 6))
        if apu.insumos:
            panel.addWidget(self.insumos, 2)
        else:
            panel.addWidget(etiqueta("APU sin desglose de insumos", "secundario"))

        panel.addWidget(etiqueta("Líneas de metrado", "titulo"))
        self.lineas = crear_tabla(
            ("Descripción", "Veces", "Largo", "Ancho", "Alto", f"Parcial ({partida.unidad})", "Regla"),
            expandir=0,
        )
        self.lineas.setAccessibleName("Líneas de metrado de la partida")
        self.lineas.setRowCount(len(partida.lineas))
        fila_afectada = 0
        guids = set(diferencia.guids) if diferencia else set()
        for fila, linea in enumerate(partida.lineas):
            medidas = [f"{medida:,.2f}" if medida is not None else "—"
                       for medida in (linea.veces, linea.largo, linea.ancho, linea.alto, linea.parcial)]
            poner_fila(self.lineas, fila, (linea.descripcion, *medidas, linea.regla), numericas=(1, 2, 3, 4, 5))
            if linea.guid in guids:
                fila_afectada = fila
        if partida.lineas:
            panel.addWidget(self.lineas, 2)
        else:
            panel.addWidget(etiqueta("Partida manual · sin líneas IFC", "secundario"))

        panel.addWidget(etiqueta("Elemento IFC", "titulo"))
        detalle = QHBoxLayout()
        self.elemento = etiqueta("", "secundario")
        self.elemento.setWordWrap(True)
        self.elemento.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        detalle.addWidget(self.elemento, 1)
        self.boton_visor = QPushButton("Encuadrar en visor")
        self.boton_visor.setObjectName("principal")
        self.boton_visor.clicked.connect(self._encuadrar)
        detalle.addWidget(self.boton_visor)
        panel.addLayout(detalle)
        self.lineas.itemSelectionChanged.connect(self._mostrar_elemento)
        if partida.lineas:
            self.lineas.selectRow(fila_afectada)
        self._mostrar_elemento()

    def _mostrar_elemento(self):
        fila = self.lineas.currentRow()
        self.guid = self.partida.lineas[fila].guid if fila >= 0 else None
        self.boton_visor.setEnabled(self.encuadrar is not None and self.guid is not None)
        if self.guid is None:
            self.elemento.setText("Sin elemento IFC asociado")
            return
        elemento = self.motor.elemento(self.guid)
        datos = " · ".join(d for d in (elemento.clase, elemento.nivel, elemento.material) if d)
        self.elemento.setText(f"{elemento.nombre} · {datos}\nGlobalId {elemento.guid}")

    def _encuadrar(self):
        self.encuadrar(self.guid)
        self.accept()
