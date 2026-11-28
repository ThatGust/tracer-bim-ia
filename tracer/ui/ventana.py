"""Ventana de presupuesto de Tracer, alimentada por Motor."""
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
import sys
import threading
from weakref import ref

from PySide6.QtCore import QSignalBlocker, Qt, Signal, Slot
from PySide6.QtGui import QColor, QFont, QIcon
from PySide6.QtWidgets import (
    QFileDialog, QMenu, QApplication, QButtonGroup, QComboBox, QFrame, QHBoxLayout, QMainWindow, QMessageBox,
    QPushButton, QSizePolicy, QSplitter, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from tracer.contratos import EventoRanuras, Version
from tracer.core.motor import Motor
from tracer.ui.aviso_costo import AvisoCosto
from tracer.ui.camara import PanelCamara
from tracer.ui.componentes import ESTILO, crear_tabla, etiqueta, mostrar_variacion, poner_fila, reajustar_panel
from tracer.ui.contratacion import DialogoContratacion
from tracer.ui.informe import InformeVariacion
from tracer.ui.trazabilidad import Trazabilidad

ORIGENES = {
    "regla": ("✓ Regla confirmada", "#0F766E"),
    "ia": ("✦ Propuesta IA", "#5B21B6"),
    "revisar": ("⚠ Revisar", "#C2410C"),
    "manual": ("Manual", "#4A5A70"),
}


class VentanaPrincipal(QMainWindow):
    version_nueva = Signal(object)
    escaneo_listo = Signal(object)  # Analisis o Exception, desde el hilo del escaneo

    def __init__(self, motor: Motor):
        super().__init__()
        self.motor = motor
        self.informe = None
        self.dialogo_contratacion = None
        self._presupuesto_mostrado = None
        self.setWindowTitle("Tracer · Presupuesto BIM")
        self.setStyleSheet(ESTILO)
        central = QWidget()
        self.setCentralWidget(central)
        self.distribucion = QVBoxLayout(central)
        self.distribucion.setContentsMargins(12, 12, 12, 12)
        self.distribucion.setSpacing(8)
        self._crear_cabecera()
        self._crear_presupuesto()
        self._crear_totales()
        self._aviso_costo = AvisoCosto(self.cabecera.parentWidget())
        self.resize(1400, 820)
        self.version_nueva.connect(self._recibir_version, Qt.ConnectionType.QueuedConnection)
        self.escaneo_listo.connect(self._mostrar_escaneo)
        ventana = ref(self)

        def avisar(version):
            destino = ventana()
            if destino is not None:
                destino.version_nueva.emit(version)

        self.motor.suscribir(avisar)
        self._cargar_versiones()
        self._cargar_propuestas()

    def _crear_cabecera(self):
        cabecera = QFrame()
        cabecera.setObjectName("cabecera")
        self.cabecera = QHBoxLayout(cabecera)
        recursos = Path(__file__).with_name("recursos")  # íconos de Jorge y logo A (output/assets_jorge, output/logo)
        logo = QIcon(str(recursos / "tracer_simbolo.svg"))
        self.setWindowIcon(logo)
        simbolo = etiqueta()
        simbolo.setPixmap(logo.pixmap(32, 32))
        self.cabecera.addWidget(simbolo)
        marca = etiqueta("Tracer", "marca")
        marca.setFont(QFont("Space Grotesk"))
        self.cabecera.addWidget(marca)
        self.cabecera.addWidget(etiqueta("DESAFÍO 3 · DATOS OFICIALES" if hasattr(self.motor, "registros") else "DATOS DE EJEMPLO", "ejemplo"))
        self.cabecera.addStretch()
        self.selector_version = QComboBox()
        self.selector_version.setMinimumWidth(210)
        self.selector_version.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.selector_version.setAccessibleName("Versión del presupuesto")
        self.selector_version.currentIndexChanged.connect(self._refrescar_presupuesto)
        self.cabecera.addWidget(self.selector_version)
        self.boton_informe = QPushButton("Informe de variación")
        self.boton_informe.setIcon(QIcon(str(recursos / "documentos.png")))
        self.boton_informe.clicked.connect(self._abrir_informe)
        self.cabecera.addWidget(self.boton_informe)
        self.boton_contratacion = QPushButton("Contratación")
        self.boton_contratacion.clicked.connect(self.abrir_contratacion)
        self.cabecera.addWidget(self.boton_contratacion)
        self.boton_camara = QPushButton("Cámara de obra")
        self.boton_camara.setIcon(QIcon(str(recursos / "tablet_ar.png")))
        self.boton_camara.setCheckable(True)
        self.boton_camara.toggled.connect(self._alternar_camara)
        self.cabecera.addWidget(self.boton_camara)
        # D-13: escaneo de obra (RealityScan o sintético). Solo detecta; el motor valoriza.
        self.boton_escaneo = QPushButton("Escaneo de obra")
        self.boton_escaneo.setIcon(QIcon(str(recursos / "cubo_ifc.png")))
        menu = QMenu(self.boton_escaneo)
        menu.addAction("Escaneo sintético de la obra (demo)", lambda: self._ejecutar_escaneo(None))
        menu.addAction("Cargar escaneo (OBJ, PLY, GLB)…", self._elegir_escaneo)
        menu.addAction("Ocultar escaneo", self._ocultar_escaneo)
        self.boton_escaneo.setMenu(menu)
        self.cabecera.addWidget(self.boton_escaneo)
        self.boton_demo = QPushButton("▶ Demo")
        self.boton_demo.setObjectName("primario")
        self.boton_demo.setToolTip("Recorrido automático: cambio de W01, informe, trazabilidad, contratación y escaneo")
        self.boton_demo.clicked.connect(lambda: __import__("tracer.ui.demo", fromlist=["iniciar_demo"]).iniciar_demo(self))
        self.cabecera.addWidget(self.boton_demo)
        self.distribucion.addWidget(cabecera)

    def _crear_presupuesto(self):
        columnas = QSplitter(Qt.Orientation.Horizontal)
        columnas.setChildrenCollapsible(False)
        columnas.setHandleWidth(4)
        self.distribucion.addWidget(columnas, 1)

        estructura = QFrame()
        estructura.setObjectName("panel")
        izquierda = QVBoxLayout(estructura)
        izquierda.addWidget(etiqueta("Estructura IFC", "titulo"))
        self.arbol = QTreeWidget()
        self.arbol.setAccessibleName("Elementos por clase IFC")
        self.arbol.setHeaderHidden(True)
        izquierda.addWidget(self.arbol)
        por_clase = defaultdict(list)
        for elemento in self.motor.elementos:
            por_clase[elemento.clase].append(elemento)
        for clase, elementos in sorted(por_clase.items()):
            rama = QTreeWidgetItem(self.arbol, [f"{clase} ({len(elementos)})"])
            rama.setToolTip(0, rama.text(0))
            for elemento in elementos:
                hoja = QTreeWidgetItem(rama, [elemento.nombre or elemento.guid])
                hoja.setData(0, Qt.ItemDataRole.UserRole, elemento.guid)
                hoja.setToolTip(0, elemento.guid)
        izquierda.addWidget(etiqueta(f"{len(self.motor.elementos)} elementos IFC", "secundario"))
        columnas.addWidget(estructura)

        centro = QSplitter(Qt.Orientation.Vertical)
        centro.setChildrenCollapsible(False)
        centro.setHandleWidth(4)
        columnas.addWidget(centro)
        self.visor = None
        try:
            from tracer.visor.visor3d import Visor3D
            if hasattr(self.motor, "registros"):  # Desafío 3: sin IFC, cajas desde las coordenadas de los registros
                from tracer.visor import mallas_desafio
                estado = self.motor.versiones[-1].ranuras
                self.visor = Visor3D.desde_mallas(mallas_desafio(self.motor.registros(estado)))
            else:
                self.visor = Visor3D(str(self.motor.ruta_ifc))
            self.arbol.itemActivated.connect(self._encuadrar_elemento)
            visor = self.visor
        except Exception as error:  # noqa: BLE001 — si el visor falla, el presupuesto y el plan B siguen funcionando
            self.visor = None
            print(f"[tracer] visor 3D no disponible: {error!r}")
            visor = etiqueta(f"Visor 3D no disponible ({type(error).__name__})", "visor")
            visor.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vistas = QStackedWidget()
        self.vistas.setMinimumHeight(140)
        self.vistas.addWidget(visor)
        contenedor = QWidget()
        columna = QVBoxLayout(contenedor)
        columna.setContentsMargins(0, 0, 0, 0)
        columna.addWidget(self.vistas, 1)
        self.barra_cobertura = None
        try:
            from tracer.visor.cobertura import BarraCobertura
            self.barra_cobertura = BarraCobertura()
            self.barra_cobertura.hide()
            columna.addWidget(self.barra_cobertura)
        except Exception as error:  # noqa: BLE001
            print(f"[tracer] barra de cobertura no disponible: {error!r}")
        centro.addWidget(contenedor)
        self._crear_camara()

        panel = QFrame()
        panel.setObjectName("panel")
        presupuesto = QVBoxLayout(panel)
        self.titulo_presupuesto = etiqueta("Presupuesto S10", "titulo")
        presupuesto.addWidget(self.titulo_presupuesto)
        self.tabla = crear_tabla(
            ("Ítem", "Descripción", "Und.", "Metrado", "P.U. (S/)", "Parcial (S/)",
             "Δ vs contrato", "Origen"), expandir=1,
        )
        self.tabla.setAccessibleName("Presupuesto S10")
        self.tabla.cellActivated.connect(self._abrir_trazabilidad_tabla)
        presupuesto.addWidget(self.tabla)
        centro.addWidget(panel)
        centro.setSizes([235, 430])
        centro.setStretchFactor(1, 1)

        columnas.addWidget(self._crear_panel_propuestas())
        columnas.setSizes([194, 866, 300])
        columnas.setStretchFactor(1, 1)

    def _crear_camara(self):
        self.panel_camara = None
        try:
            from tracer.captura.camara import Captura
            captura = Captura(self.motor)
        except Exception as error:  # noqa: BLE001 — sin cámara, el plan B sigue disponible
            print(f"[tracer] captura no disponible: {error!r}")
            self.boton_camara.setEnabled(False)
            self.boton_camara.setToolTip("Cámara no disponible: usa el plan B")
            return
        self.panel_camara = PanelCamara(captura)
        self.vistas.addWidget(self.panel_camara)

    def _alternar_camara(self, activa):
        if activa:
            self.vistas.setCurrentWidget(self.panel_camara)
            self.panel_camara.iniciar()
        else:
            self.panel_camara.detener()
            self.vistas.setCurrentIndex(0)

    def closeEvent(self, evento):
        self.boton_camara.setChecked(False)
        if self.informe is not None:
            self.informe.close()
        if self.dialogo_contratacion is not None:
            self.dialogo_contratacion.close()
        super().closeEvent(evento)

    def _crear_panel_propuestas(self):
        panel = QFrame()
        panel.setObjectName("panel")
        derecha = QVBoxLayout(panel)
        derecha.addWidget(etiqueta("Partida propuesta", "titulo"))
        derecha.addWidget(etiqueta("Revisión de IA · obra actual", "secundario"))
        self.selector_propuesta = QComboBox()
        self.selector_propuesta.setAccessibleName("Elemento pendiente de revisión")
        self.selector_propuesta.currentIndexChanged.connect(self._mostrar_propuesta)
        derecha.addWidget(self.selector_propuesta)
        self.resumen_propuesta = etiqueta()
        self.resumen_propuesta.setWordWrap(True)
        derecha.addWidget(self.resumen_propuesta)
        self.advertencia_propuesta = etiqueta()
        self.advertencia_propuesta.setStyleSheet("color: #C2410C;")
        derecha.addWidget(self.advertencia_propuesta)
        self.detalle_propuesta = etiqueta("", "secundario")
        self.detalle_propuesta.setWordWrap(True)
        derecha.addWidget(self.detalle_propuesta)
        self.confirmar = QPushButton("Confirmar partida")
        self.confirmar.setIcon(QIcon(str(Path(__file__).with_name("recursos") / "metrado.png")))
        self.confirmar.setObjectName("principal")
        self.confirmar.clicked.connect(self._confirmar_propuesta)
        derecha.addWidget(self.confirmar)
        derecha.addStretch()
        self._crear_plan_b(derecha)
        return panel

    def _crear_plan_b(self, derecha):
        derecha.addWidget(etiqueta("Plan B · Obra manual", "titulo"))
        self.botones_ranuras = {}
        self.grupos_ranuras = {}
        for ranura, datos in self.motor.ranuras["ranuras"].items():
            rotulo = etiqueta(f"{ranura} · {datos['nombre']}", "secundario")
            rotulo.setWordWrap(True)
            derecha.addWidget(rotulo)
            fila = QHBoxLayout()
            grupo = QButtonGroup(self)
            botones = {}
            for variante in datos["variantes"]:
                boton = QPushButton(variante.capitalize())
                boton.setAccessibleName(f"{ranura} · {variante}")
                boton.setCheckable(True)
                boton.clicked.connect(
                    lambda _marcado, r=ranura, v=variante: self._aplicar_variante(r, v)
                )
                grupo.addButton(boton)
                fila.addWidget(boton)
                botones[variante] = boton
            derecha.addLayout(fila)
            self.botones_ranuras[ranura] = botones
            self.grupos_ranuras[ranura] = grupo

    def _aplicar_variante(self, ranura, variante):
        try:
            self.motor.aplicar_ranuras(EventoRanuras({ranura: variante}, {}, "manual"))
        except (OSError, ValueError) as error:
            self._mostrar_ranuras(self.motor.versiones[-1].ranuras)
            QMessageBox.warning(self, "Error al aplicar la variante", str(error))

    def _mostrar_ranuras(self, activas):
        for ranura, botones in self.botones_ranuras.items():
            grupo = self.grupos_ranuras[ranura]
            grupo.setExclusive(False)
            for variante, boton in botones.items():
                activa = variante == activas.get(ranura)
                boton.setChecked(activa)
                boton.setText(f"✓ {variante.capitalize()}" if activa else variante.capitalize())
            grupo.setExclusive(True)

    @Slot(object)
    def _recibir_version(self, version: Version):
        if self.selector_version.findData(version.version) == -1:
            self._cargar_versiones()
            self._cargar_propuestas()

    def _crear_totales(self):
        panel = QFrame()
        panel.setObjectName("panel")
        barra = QHBoxLayout(panel)
        self.costo_directo, self.gastos_generales, self.utilidad, self.igv, self.total = (
            etiqueta() for _ in range(5)
        )
        for importe in (self.costo_directo, self.gastos_generales, self.utilidad, self.igv, self.total):
            barra.addWidget(importe)
        self.costo_directo.setStyleSheet("font-weight: 700;")
        self.total.setStyleSheet("font-weight: 700;")
        barra.addStretch()
        self.variacion = etiqueta()
        self.variacion.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)
        barra.addWidget(self.variacion)
        self.distribucion.addWidget(panel)

    def _cargar_versiones(self):
        versiones = self.motor.versiones
        self.contrato = next((v.version for v in reversed(versiones) if v.fuente == "contrato"),
                             versiones[0].version)
        with QSignalBlocker(self.selector_version):
            self.selector_version.clear()
            for version in versiones:
                fuente = {"contrato": "Contrato", "modelo": "Modelo"}.get(version.fuente, "Según lo construido")
                self.selector_version.addItem(f"{fuente} · v{version.version}", version.version)
                self.selector_version.setItemData(
                    self.selector_version.count() - 1,
                    f"{version.ts} · {version.nota or version.fuente}", Qt.ItemDataRole.ToolTipRole,
                )
            self.selector_version.setCurrentIndex(len(versiones) - 1)
        self._mostrar_ranuras(versiones[-1].ranuras)
        self._refrescar_presupuesto()

    def _refrescar_presupuesto(self):
        version = self.selector_version.currentData()
        if version is None:
            return
        presupuesto = self.motor.presupuesto(version)
        base = self.motor.presupuesto(self.contrato)
        self.diferencias = {d.item: d for d in self.motor.comparar(self.contrato, version)}
        self.partidas = {p.item: p for p in presupuesto.partidas}
        self.eliminadas = {p.item: p for p in base.partidas if p.item not in self.partidas}
        eliminadas = self.eliminadas
        self.titulo_presupuesto.setText(f"Presupuesto S10 · v{version}  /  Contrato v{self.contrato}")
        self.tabla.setRowCount(len(self.partidas) + len(eliminadas))
        for fila, item in enumerate(sorted(self.partidas.keys() | eliminadas.keys())):
            partida = self.partidas.get(item) or eliminadas[item]
            diferencia = self.diferencias.get(item)
            origen, color = ORIGENES[partida.origen]
            metrado = f"{partida.metrado:,.2f}"
            parcial = f"{partida.parcial:,.2f}"
            if item in eliminadas:
                metrado = f"{diferencia.metrado_despues:,.2f}"
                parcial, origen, color = "—", "Retirada", "#4A5A70"
            poner_fila(self.tabla, fila, (
                item, partida.descripcion, partida.unidad, metrado, f"{partida.precio_unitario:,.2f}",
                parcial, "", origen,
            ), numericas=(3, 4, 5, 6))
            mostrar_variacion(self.tabla.item(fila, 6), diferencia.variacion if diferencia else 0)
            self.tabla.item(fila, 7).setForeground(QColor(color))
        self._mostrar_totales(presupuesto, base)
        if self.informe is not None and self.informe.isVisible():
            self.informe.actualizar(self.contrato, version, list(self.diferencias.values()))
        if self.visor is not None:
            estado = next(v.ranuras for v in self.motor.versiones if v.version == version)
            if hasattr(self.motor, "registros"):
                from tracer.visor import mallas_desafio
                self.visor.actualizar_mallas(mallas_desafio(self.motor.registros(estado)))
            else:
                self.visor.mostrar_estado(estado)
            # Integración: lo que difiere del contrato se ve en cian (AGENTS.md §5, "según lo construido")
            cambiados = sorted({g for d in self.diferencias.values() for g in d.guids})
            self.visor.resaltar(cambiados, "obra" if cambiados else "limpiar")

        anterior = self._presupuesto_mostrado
        self._presupuesto_mostrado = presupuesto
        if anterior is not None and anterior.version != version:
            self.mostrar_aviso_costo(
                anterior.costo_directo, presupuesto.costo_directo, self._texto_cambio(anterior.version, version),
            )

    def _texto_cambio(self, anterior, actual):
        estados = {v.version: v.ranuras for v in self.motor.versiones}
        antes, despues = estados[anterior], estados[actual]
        cambios = [r for r in antes.keys() | despues.keys() if antes.get(r) != despues.get(r)]
        if len(cambios) == 1:
            ranura = cambios[0]
            nombre = self.motor.ranuras["ranuras"].get(ranura, {}).get("nombre")
            variante = despues.get(ranura)
            if nombre and variante:
                return f"{ranura} · {nombre} → {variante.upper()}"
        return f"versión v{anterior} → v{actual}"

    def mostrar_aviso_costo(self, cd_antes: Decimal, cd_despues: Decimal, texto: str):
        """Proyecta el cambio entre dos costos directos obtenidos del motor."""
        self._aviso_costo.mostrar(cd_antes, cd_despues, texto)

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        if self._aviso_costo.isVisible():
            self._aviso_costo.ubicar()

    def _abrir_informe(self):
        if self.informe is None:
            self.informe = InformeVariacion(self.motor, self)
            self.informe.tabla.cellActivated.connect(self._abrir_trazabilidad_informe)
        self.informe.actualizar(self.contrato, self.selector_version.currentData(), list(self.diferencias.values()))
        self.informe.show()
        self.informe.raise_()
        self.informe.activateWindow()

    def abrir_contratacion(self):
        version = self.selector_version.currentData()
        if self.dialogo_contratacion is None or self.dialogo_contratacion.version != version:
            if self.dialogo_contratacion is not None:
                self.dialogo_contratacion.close()
                self.dialogo_contratacion.deleteLater()
            self.dialogo_contratacion = DialogoContratacion(self.motor, version, self)
        self.dialogo_contratacion.open()
        return self.dialogo_contratacion

    def _abrir_trazabilidad_tabla(self, fila, _columna):
        self._abrir_trazabilidad(self.tabla.item(fila, 0).text(), self)

    def _abrir_trazabilidad_informe(self, fila, _columna):
        self._abrir_trazabilidad(self.informe.tabla.item(fila, 0).text(), self.informe)

    def _abrir_trazabilidad(self, item, parent):
        version = self.selector_version.currentData()
        partida = self.partidas.get(item)
        if partida is None:
            version = self.contrato
            partida = self.eliminadas[item]

        def encuadrar(guid):
            self.selector_version.setCurrentIndex(self.selector_version.findData(version))
            self.boton_camara.setChecked(False)
            self.raise_()
            self.activateWindow()
            self.visor.encuadrar(guid)

        dialogo = Trazabilidad(self.motor, partida, version, self.diferencias.get(item),
                               encuadrar if self.visor is not None else None, parent)
        dialogo.open()

    def _mostrar_totales(self, presupuesto, base):
        for etiqueta_importe, abreviatura, importe in (
            (self.costo_directo, "CD", presupuesto.costo_directo),
            (self.gastos_generales, "GG", presupuesto.gastos_generales),
            (self.utilidad, "Utilidad", presupuesto.utilidad),
            (self.igv, "IGV", presupuesto.igv),
            (self.total, "Total", presupuesto.total),
        ):
            etiqueta_importe.setText(f"{abreviatura} S/ {importe:,.2f}")
        antes, despues = base.costo_directo, presupuesto.costo_directo
        if despues == antes:
            self.variacion.setStyleSheet("color: #4A5A70;")
            self.variacion.setText("Sin variación de costo directo")
        else:
            signo, color = ("▲ +", "#B42318") if despues > antes else ("▼ −", "#1E6B3A")
            self.variacion.setStyleSheet(f"color: {color}; font-weight: 700;")
            self.variacion.setText(f"{signo} CD  S/ {antes:,.2f} → {despues:,.2f}")
        reajustar_panel(self.variacion)

    def _cargar_propuestas(self):
        propuestas = sorted(self.motor.pendientes_ia(), key=lambda propuesta: propuesta.confianza, reverse=True)
        with QSignalBlocker(self.selector_propuesta):
            self.selector_propuesta.clear()
            for propuesta in propuestas:
                elemento = self.motor.elemento(propuesta.guid)
                self.selector_propuesta.addItem(elemento.nombre or elemento.guid, propuesta)
        self.selector_propuesta.setEnabled(bool(propuestas))
        self._mostrar_propuesta()

    def _mostrar_propuesta(self):
        propuesta = self.selector_propuesta.currentData()
        self.confirmar.setEnabled(bool(propuesta and propuesta.item))
        revisar = propuesta is not None and propuesta.confianza < 85
        self.advertencia_propuesta.setText("⚠ Revisar · confianza baja" if revisar else "")
        self.advertencia_propuesta.setVisible(revisar)
        if propuesta is None:
            self.resumen_propuesta.setText("Sin partidas pendientes")
            self.resumen_propuesta.setStyleSheet("color: #4A5A70;")
            self.detalle_propuesta.clear()
            reajustar_panel(self.detalle_propuesta)
            return
        elemento = self.motor.elemento(propuesta.guid)
        partida = f"{propuesta.item} · {propuesta.descripcion}" if propuesta.item else propuesta.descripcion
        self.resumen_propuesta.setText(f"✦ {propuesta.confianza} %\n{partida}")
        self.resumen_propuesta.setStyleSheet("color: #5B21B6; font-weight: 700;")
        detalle = [" · ".join(d for d in (elemento.clase, elemento.nivel, elemento.material) if d),
                   propuesta.porque]
        if propuesta.alternativas:
            detalle.append("Alternativas\n" + "\n".join(
                f"{item} · {confianza} %" for item, confianza in propuesta.alternativas
            ))
        self.detalle_propuesta.setText("\n\n".join(filter(None, detalle)))
        reajustar_panel(self.detalle_propuesta)

    def _confirmar_propuesta(self):
        propuesta = self.selector_propuesta.currentData()
        if propuesta is None or propuesta.item is None:
            return
        try:
            self.motor.confirmar_plantilla(propuesta.item)
        except OSError as error:
            QMessageBox.warning(self, "Error al confirmar", str(error))
            return
        self._cargar_propuestas()
        self._refrescar_presupuesto()
        if any(self.selector_propuesta.itemData(i).guid == propuesta.guid
               for i in range(self.selector_propuesta.count())):
            self.statusBar().showMessage("⚠ Revisar: el elemento sigue pendiente en el motor.", 7000)

    def _encuadrar_elemento(self, hoja, _columna):
        guid = hoja.data(0, Qt.ItemDataRole.UserRole)
        if guid:
            self.boton_camara.setChecked(False)
            self.visor.encuadrar(guid)


    # --- Escaneo de obra (D-13) ---
    def _elegir_escaneo(self):
        ruta, _ = QFileDialog.getOpenFileName(self, "Cargar escaneo", str(self.motor.data / "escaneos"),
                                              "Escaneos (*.obj *.ply *.glb *.gltf *.stl)")
        if ruta:
            self._ejecutar_escaneo(ruta)

    def _ejecutar_escaneo(self, ruta):
        """ruta=None: escaneo sintético desde el IFC con la obra 'según lo construido' (V-2 ancha)."""
        self.boton_escaneo.setEnabled(False)
        self.boton_escaneo.setText("Escaneando…")
        if self.barra_cobertura is not None:
            self.barra_cobertura.show()
            self.barra_cobertura.set_valor(0.0, "procesando el escaneo…")
            self.barra_cobertura.animar_hasta(0.6, 2500, "procesando el escaneo…")
        estado = {**self.motor.registro.actual.ranuras, "R1": "ancha"}

        def trabajo():
            try:
                from tracer.escaneo import flujo
                analisis = flujo.analizar_archivo(ruta, self.motor) if ruta else flujo.analizar_sintetico(self.motor, estado)
                self.escaneo_listo.emit(analisis)
            except Exception as error:  # noqa: BLE001
                self.escaneo_listo.emit(error)

        threading.Thread(target=trabajo, name="tracer-escaneo", daemon=True).start()

    @Slot(object)
    def _mostrar_escaneo(self, analisis):
        self.boton_escaneo.setEnabled(True)
        self.boton_escaneo.setText("Escaneo de obra")
        if isinstance(analisis, Exception):
            if self.barra_cobertura is not None:
                self.barra_cobertura.hide()
            QMessageBox.warning(self, "Escaneo de obra", f"No se pudo analizar el escaneo: {analisis}")
            return
        from tracer.escaneo import flujo
        resultado = analisis.resultado
        completos = sum(1 for e in resultado.elementos if e.cobertura >= 0.5)
        etiqueta_fuente = "escaneo sintético" if analisis.sintetico else "escaneo de obra"
        detalle = f"{completos} de {len(resultado.elementos)} elementos · {etiqueta_fuente}"
        if self.barra_cobertura is not None:
            self.barra_cobertura.animar_hasta(resultado.cobertura_total, 1200, detalle)
        self.vistas.setCurrentIndex(0)
        if self.visor is not None:
            self.visor.mostrar_escaneo(analisis.nube, analisis.distancias, resultado.tolerancia)
        flujo.aplicar(self.motor, resultado)  # el motor crea la versión y valoriza; la UI se refresca por su señal

    def _ocultar_escaneo(self):
        if self.visor is not None:
            self.visor.ocultar_escaneo()
        if self.barra_cobertura is not None:
            self.barra_cobertura.hide()

def main():
    aplicacion = QApplication(sys.argv)
    aplicacion.setApplicationName("Tracer")
    fuente = QFont()
    fuente.setFamilies(["Inter", "Segoe UI", "DejaVu Sans"])
    aplicacion.setFont(fuente)
    ventana = VentanaPrincipal(Motor())
    ventana.show()
    return aplicacion.exec()
