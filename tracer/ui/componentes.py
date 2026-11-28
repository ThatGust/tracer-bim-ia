"""Estilo y presentación de datos compartidos por las pantallas."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase
from PySide6.QtWidgets import QHeaderView, QLabel, QTableWidget, QTableWidgetItem

ESTILO = """
QMainWindow, QDialog { background: #F4F6F9; }
QWidget { color: #13233A; }
QFrame#cabecera { background: #13233A; border-radius: 6px; }
QLabel#marca { color: white; font-size: 23px; font-weight: 700; }
QLabel#ejemplo {
    background: #F4F6F9; color: #13233A; border-radius: 4px;
    padding: 5px 8px; font-weight: 700;
}
QLabel#titulo { font-size: 18px; font-weight: 700; }
QLabel#secundario { color: #4A5A70; }
QFrame#panel { background: white; border: 1px solid #D7DFE9; border-radius: 6px; }
QSplitter::handle { background: #D7DFE9; }
QLabel#visor { background: #E7ECF2; color: #4A5A70; font-size: 16px; }
QLabel#vista_camara { background: #13233A; color: white; }
QPlainTextEdit { background: white; border: 1px solid #D7DFE9; border-radius: 4px; }
QTableWidget, QTreeWidget {
    background: white; alternate-background-color: #F4F6F9;
    border: 0; selection-background-color: #E0EBF7; selection-color: #13233A;
}
QTableWidget::item:selected, QTreeWidget::item:selected { background: #E0EBF7; color: #13233A; }
QHeaderView::section {
    background: #F4F6F9; color: #4A5A70; border: 0;
    border-bottom: 1px solid #D7DFE9; padding: 6px; font-weight: 700;
}
QComboBox QAbstractItemView { background: white; selection-background-color: #E0EBF7; }
QPushButton, QComboBox {
    background: white; border: 1px solid #8292A7; border-radius: 4px;
    padding: 5px 9px;
}
QPushButton#principal { background: #E8A33D; border-color: #E8A33D; font-weight: 700; }
QPushButton:hover, QComboBox:hover { border-color: #13233A; }
QPushButton:focus, QComboBox:focus { border: 2px solid #0369A1; padding: 4px 8px; }
QPushButton:checked { background: #E0EBF7; border-color: #0369A1; }
QPushButton:disabled, QPushButton#principal:disabled, QComboBox:disabled {
    color: #4A5A70; background: #E7ECF2; border-color: #D7DFE9;
}
"""


def etiqueta(texto="", nombre=""):
    etiqueta = QLabel(texto)
    etiqueta.setTextFormat(Qt.TextFormat.PlainText)
    etiqueta.setObjectName(nombre)
    return etiqueta


def reajustar_panel(widget):
    # Qt puede conservar la geometría previa de una etiqueta al cambiar su texto.
    distribucion = widget.parentWidget().layout()
    distribucion.invalidate()
    distribucion.activate()


def crear_tabla(columnas, expandir):
    tabla = QTableWidget(0, len(columnas))
    tabla.setHorizontalHeaderLabels(columnas)
    tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    tabla.horizontalHeader().setSectionResizeMode(expandir, QHeaderView.ResizeMode.Stretch)
    tabla.verticalHeader().hide()
    tabla.verticalHeader().setDefaultSectionSize(30)
    tabla.setAlternatingRowColors(True)
    tabla.setShowGrid(False)
    tabla.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    tabla.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    tabla.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
    return tabla


def poner_fila(tabla, fila, valores, numericas=()):
    for columna, valor in enumerate(valores):
        celda = QTableWidgetItem(str(valor))
        celda.setToolTip(celda.text())
        if columna in numericas:
            celda.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            celda.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        tabla.setItem(fila, columna, celda)


def mostrar_variacion(celda, monto):
    texto, color = formato_variacion(monto)
    celda.setText(texto)
    celda.setForeground(QColor(color))


def formato_variacion(monto):
    if monto > 0:
        return f"▲ +{monto:,.2f}", "#B42318"
    if monto < 0:
        return f"▼ −{abs(monto):,.2f}", "#1E6B3A"
    return "—", "#4A5A70"
