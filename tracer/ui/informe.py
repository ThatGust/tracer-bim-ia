"""Comparación de versiones y explicación técnica del motor."""
from threading import Thread
from weakref import ref

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import QDialog, QPlainTextEdit, QVBoxLayout

from tracer.ui.componentes import crear_tabla, etiqueta, mostrar_variacion, poner_fila


class InformeVariacion(QDialog):
    explicacion_lista = Signal(int, object)

    def __init__(self, motor, parent):
        super().__init__(parent)
        self.motor = motor
        self.consulta = 0
        self.setWindowTitle("Tracer · Informe de variación")
        self.resize(880, 590)
        panel = QVBoxLayout(self)
        panel.addWidget(etiqueta("DESAFÍO 3 · DATOS OFICIALES" if hasattr(motor, "registros") else "DATOS DE EJEMPLO", "ejemplo"))
        self.titulo = etiqueta("", "titulo")
        panel.addWidget(self.titulo)
        panel.addWidget(etiqueta("Partidas afectadas", "secundario"))
        self.tabla = crear_tabla(
            ("Ítem", "Descripción", "Und.", "Metrado antes", "Metrado después", "P.U. (S/)", "Variación (S/)"),
            expandir=1,
        )
        self.tabla.setAccessibleName("Partidas afectadas")
        panel.addWidget(self.tabla, 2)
        panel.addWidget(etiqueta("Informe técnico", "secundario"))
        self.tecnico = QPlainTextEdit()
        self.tecnico.setAccessibleName("Informe técnico")
        self.tecnico.setReadOnly(True)
        panel.addWidget(self.tecnico, 2)
        self.origen = etiqueta("", "secundario")
        panel.addWidget(self.origen)
        self.explicacion = QPlainTextEdit()
        self.explicacion.setAccessibleName("Explicación de la variación")
        self.explicacion.setReadOnly(True)
        panel.addWidget(self.explicacion, 1)
        self.explicacion_lista.connect(self._mostrar_explicacion, Qt.ConnectionType.QueuedConnection)

    def actualizar(self, contrato, version, diferencias):
        self.titulo.setText(f"Informe de variación · Contrato v{contrato} → v{version}")
        self.tabla.setRowCount(len(diferencias))
        for fila, diferencia in enumerate(diferencias):
            poner_fila(self.tabla, fila, (
                diferencia.item, diferencia.descripcion, diferencia.unidad,
                f"{diferencia.metrado_antes:,.2f}", f"{diferencia.metrado_despues:,.2f}",
                f"{diferencia.precio_unitario:,.2f}", "",
            ), numericas=(3, 4, 5, 6))
            mostrar_variacion(self.tabla.item(fila, 6), diferencia.variacion)
        self.tecnico.clear()
        self.explicacion.clear()
        self.origen.setText("Preparando explicación…")
        self.consulta += 1
        consulta, motor, panel = self.consulta, self.motor, ref(self)

        def explicar():
            try:
                resultado = motor.explicar(contrato, version)
            except Exception as error:
                resultado = ([], str(error), None)
            destino = panel()
            if destino is not None:
                destino.explicacion_lista.emit(consulta, resultado)

        # El motor puede consultar una API mientras el presupuesto sigue disponible.
        Thread(target=explicar, daemon=True).start()

    @Slot(int, object)
    def _mostrar_explicacion(self, consulta, resultado):
        if consulta != self.consulta:
            return
        lineas, texto, origen = resultado
        self.tecnico.setPlainText("\n".join(lineas))
        if origen is None:
            self.origen.setText("⛔ Error al generar la explicación")
            self.origen.setStyleSheet("color: #8C1D18;")
        else:
            self.origen.setText(f"Explicación · origen: {origen}")
            self.origen.setStyleSheet("color: #5B21B6;" if origen == "api" else "")
            if origen == "api":
                self.origen.setText(f"✦ {self.origen.text()}")
        self.explicacion.setPlainText(texto)
