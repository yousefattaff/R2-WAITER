"""Orders UI embedded in the main QStackedWidget."""

from __future__ import annotations

from PyQt5 import uic
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QApplication,
    QGridLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import settings
import src.resources_rc  # noqa: F401 — Qt resources for orders.ui

_QMAX = (1 << 24) - 1

# Tray slot layouts live on these children of widget_2 (see orders.ui).
_TRAY_HOLDERS = ("gridLayoutWidget", "gridLayoutWidget_2", "gridLayoutWidget_4")


def _lift_embedded_shell(win: QMainWindow) -> None:
    """Relax only outer chrome sizes for fullscreen. Do not touch robot/tray internals."""
    win.setMinimumSize(0, 0)
    win.setMaximumSize(_QMAX, _QMAX)
    cw = win.centralWidget()
    if cw is not None:
        cw.setMinimumSize(0, 0)
        cw.setMaximumSize(_QMAX, _QMAX)
    sw = win.findChild(QStackedWidget, "stackedWidget")
    if sw is not None:
        sw.setMinimumSize(0, 0)
        sw.setMaximumSize(_QMAX, _QMAX)
        for i in range(sw.count()):
            page = sw.widget(i)
            if page is not None:
                page.setMinimumSize(0, 0)
                page.setMaximumSize(_QMAX, _QMAX)


class OrdersWindow(QMainWindow):
    navigate_to_webview = pyqtSignal()
    dispatch_signal = pyqtSignal(list)

    def __init__(self, face_stack):
        super().__init__()
        self.face_stack = face_stack
        self.tables: list = []
        self._selected_table_ids: list[str] = []  # Track selected table numbers
        self._robot_x = 0.0
        self._robot_y = 0.0

        uic.loadUi(str(settings.paths.ui_file), self)
        self.setWindowFlags(Qt.Widget)
        _lift_embedded_shell(self)
        cw = self.centralWidget()
        if cw is not None:
            cw.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self._wire_buttons()
        self._init_trays()
        self._init_table_buttons()
        self._status_label = self.findChild(QLabel, "status_label")
        self.navigate_to_webview.connect(lambda: None)
        self._go_to_webview()

    def _go_to_webview(self):
        self.navigate_to_webview.emit()

    def _navigate_to(self, page_name):
        for i in range(self.stackedWidget.count()):
            if self.stackedWidget.widget(i).objectName() == page_name:
                self.stackedWidget.setCurrentIndex(i)
                return

    def _wire_buttons(self):
        self.stackedWidget = self.findChild(QStackedWidget, "stackedWidget")

        def btn(name):
            return self.findChild(QPushButton, name)

        btn("trays_icon").clicked.connect(lambda: self._navigate_to("tray_page"))
        btn("settings_icon").clicked.connect(lambda: self._navigate_to("settings_page"))
        btn("exit_with_icon").clicked.connect(self._go_to_webview)
        btn("SetOff").clicked.connect(self._on_set_off)

    def _init_trays(self):
        """Find tray holders and prepare labels for table assignment."""
        w2 = self.findChild(QWidget, "widget_2")
        self.tray_labels = []
        
        if w2 is None:
            print("DEBUG: widget_2 (robot body) not found!")
            return

        for i, holder_name in enumerate(_TRAY_HOLDERS):
            holder = w2.findChild(QWidget, holder_name)
            if holder is not None:
                # Remove layout to prevent interference with our overlay
                if holder.layout():
                    while holder.layout().count():
                        item = holder.layout().takeAt(0)
                        if item.widget(): item.widget().deleteLater()
                    # We'll use absolute positioning for the label to ensure it's on top
                
                label = QLabel("-", holder)
                label.setAlignment(Qt.AlignCenter)
                label.setAttribute(Qt.WA_TransparentForMouseEvents)
                label.setGeometry(0, 0, holder.width(), holder.height())
                label.show()
                
                self.tray_labels.append(label)
                holder.raise_()
                self._update_tray_style(label, None)
                print(f"DEBUG: Initialized tray holder {holder_name}")
            else:
                print(f"DEBUG: Tray holder {holder_name} not found!")

    def _update_tray_style(self, label, table_id):
        if table_id:
            label.setText(f"T{table_id}")
            label.setStyleSheet("""
                QLabel {
                    color: #FFFFFF;
                    background-color: #00A3FF;
                    border: 3px solid #FFFFFF;
                    border-radius: 10px;
                    font-weight: bold;
                    font-size: 28px;
                }
            """)
        else:
            label.setText("")
            label.setStyleSheet("background-color: transparent; border: none;")

    def _update_trays_ui(self):
        """Update the labels in the robot graphic to match selection."""
        for i, label in enumerate(self.tray_labels):
            tid = self._selected_table_ids[i] if i < len(self._selected_table_ids) else None
            self._update_tray_style(label, tid)
            # Ensure label fills the holder even if it resized
            if label.parentWidget():
                label.setGeometry(0, 0, label.parentWidget().width(), label.parentWidget().height())

    def _init_table_buttons(self):
        """Find buttons in the existing UI layout and connect them."""
        self.table_buttons = {}
        # We search the whole window for buttons named 'button1', 'button2', etc.
        for i in range(1, settings.tables.total_count + 1):
            btn_id = f"button{i}"
            b = self.findChild(QPushButton, btn_id)
            if not b:
                continue
            
            # Fix font size -1 error
            font = b.font()
            font.setPointSize(16)
            b.setFont(font)

            b.clicked.connect(self._on_table_clicked)
            b.setProperty("table_num", str(i))
            self.table_buttons[str(i)] = b
            self._update_button_style(b, False)

    def _update_button_style(self, btn, selected):
        if selected:
            btn.setStyleSheet("""
                QPushButton {
                    background-color: #37AEE2;
                    color: white;
                    border-radius: 12px;
                    border: 4px solid #FFFFFF;
                    font-weight: bold;
                    font-size: 18px;
                }
            """)
        else:
            # Respect the original UI size by not setting min/max here unless needed
            btn.setStyleSheet("""
                QPushButton {
                    background-color: #313a46;
                    color: #cbd5e0;
                    border-radius: 12px;
                    border: 2px solid #4a5568;
                    font-size: 16px;
                }
                QPushButton:hover {
                    background-color: #4a5568;
                    border-color: #37AEE2;
                }
            """)

    def _on_table_clicked(self):
        # Allow selection even if busy, just can't Set Off again
        btn = self.sender()
        table_num = btn.property("table_num")
        
        if table_num in self._selected_table_ids:
            # Deselect
            self._selected_table_ids.remove(table_num)
            self._update_button_style(btn, False)
        else:
            # Select if we have room (max 3 trays)
            if len(self._selected_table_ids) < 3:
                self._selected_table_ids.append(table_num)
                self._update_button_style(btn, True)
        
        self._update_trays_ui()

    def _update_trays_ui(self):
        """Update the labels in the robot graphic to match selection."""
        for i, label in enumerate(self.tray_labels):
            if i < len(self._selected_table_ids):
                label.setText(f"T{self._selected_table_ids[i]}")
                label.setStyleSheet("color: #37AEE2; font-weight: bold; font-size: 24px; background: rgba(255,255,255,30); border-radius: 5px;")
            else:
                label.setText("-")
                label.setStyleSheet("color: #718096; font-weight: bold; font-size: 20px; background: transparent;")

    def _set_busy(self, busy: bool):
        """Enable/Disable interactions during navigation with premium styling."""
        self._busy = busy
        set_off_btn = self.findChild(QPushButton, "SetOff")
        if set_off_btn:
            set_off_btn.setEnabled(not busy)
            if busy:
                set_off_btn.setText("NAVIGATING...")
                set_off_btn.setStyleSheet("""
                    QPushButton {
                        background-color: #2D3748;
                        color: #718096;
                        border: 2px solid #4A5568;
                        border-radius: 12px;
                        font-size: 20px;
                        font-weight: bold;
                        padding: 12px;
                    }
                """)
            else:
                set_off_btn.setText("SET OFF")
                set_off_btn.setStyleSheet("""
                    QPushButton {
                        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #37AEE2, stop:1 #1E96C8);
                        color: white;
                        border: 2px solid #FFFFFF;
                        border-radius: 12px;
                        font-size: 22px;
                        font-weight: bold;
                        padding: 12px;
                    }
                    QPushButton:hover {
                        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #4ABFF5, stop:1 #27A7DB);
                    }
                    QPushButton:pressed {
                        background: #1E96C8;
                    }
                """)

    def _on_set_off(self):
        if not self._selected_table_ids:
            return
            
        self._set_busy(True)
        # Build list of button names for navigation
        self.tables = [f"button{tid}" for tid in self._selected_table_ids]
        self.tables.append("kitchen")
        
        self.dispatch_signal.emit(self.tables)
        
        # Clear selection on robot body after sending
        for tid in self._selected_table_ids:
            if tid in self.table_buttons:
                self._update_button_style(self.table_buttons[tid], False)
        
        self._selected_table_ids = []
        self._update_trays_ui()
        
        self.navigate_to_webview.emit()
        self._set_status("Navigating...")

    def handle_robot_status(self, status: str):
        parts = status.split(":")
        event = parts[0]
        target = parts[1] if len(parts) > 1 else ""

        if event == "arrived":
            self._set_status(f"Arrived: {target}")
        elif event == "navigating":
            dist = parts[2].replace("dist=", "") if len(parts) > 2 else "?"
            self._set_status(f"→ {target} ({dist}m)")
        elif event == "returning":
            self._set_status("Returning to kitchen...")
        elif event in ["done", "failed", "stuck"]:
            self._set_busy(False)
            if event == "done":
                self._set_status("All orders complete!")
            elif event == "failed":
                self._set_status(f"Failed: {target}")
            elif event == "stuck":
                self._set_status("Stuck — recovering...")

    def update_robot_position(self, x: float, y: float):
        self._robot_x = x
        self._robot_y = y

    def _set_status(self, text: str):
        if self._status_label:
            self._status_label.setText(text)
