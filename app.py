#!/usr/bin/env python3

from __future__ import annotations

import json
import os
import sys
import random

from PyQt5 import QtCore
from PyQt5.QtCore import QEvent, QObject, QUrl, pyqtSlot, QTimer
from PyQt5.QtWebChannel import QWebChannel
from PyQt5.QtWebEngineWidgets import QWebEnginePage, QWebEngineScript, QWebEngineView
from PyQt5.QtWidgets import (
    QApplication,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import settings
from src.orders_window import OrdersWindow
from src.ros2_bridge import Ros2Bridge

class _Bridge(QObject):
    def __init__(self, stack, parent=None):
        super().__init__(parent)
        self._stack = stack

    @pyqtSlot()
    def goToAnotherPage(self):
        self._stack.setCurrentIndex(1)


class _DblClickFilter(QtCore.QObject):
    def __init__(self, stack):
        super().__init__()
        self._stack = stack

    def eventFilter(self, watched, event):
        if event.type() == QEvent.MouseButtonDblClick:
            self._stack.setCurrentIndex(1)
            return True
        return super().eventFilter(watched, event)


def main():
    QtCore.QCoreApplication.setAttribute(QtCore.Qt.AA_ShareOpenGLContexts, True)
    app = QApplication(sys.argv)
    stack = QStackedWidget()

    view = QWebEngineView()
    view.installEventFilter(_DblClickFilter(stack))
    web_page = QWebEnginePage()
    view.setPage(web_page)

    inj = QWebEngineScript()
    inj.setName("turtle_face_config")
    inj.setInjectionPoint(QWebEngineScript.DocumentCreation)
    inj.setWorldId(QWebEngineScript.MainWorld)
    inj.setSourceCode(
        "window.ROBOT_ROSBRIDGE_URL = "
        + json.dumps(settings.turtle.rosbridge_url)
        + ";\nwindow.ROBOT_CMD_VEL_TOPIC = "
        + json.dumps(settings.turtle.cmd_vel_topic)
        + ";\nwindow.ROBOT_CMD_VEL_MESSAGE_TYPE = "
        + json.dumps(settings.turtle.cmd_vel_message_type)
        + ";\n"
    )
    web_page.scripts().insert(inj)

    ch = QWebChannel()
    _py_web_bridge = _Bridge(stack, web_page)
    ch.registerObject("pythonObject", _py_web_bridge)
    web_page.setWebChannel(ch)
    view.load(
        QUrl.fromLocalFile(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
        )
    )

    orders_win = OrdersWindow(face_stack=stack)

    # ─── ROS2 BRIDGE WIRING ───────────────────────────────────
    bridge = Ros2Bridge()
    bridge.expression_signal.connect(
        lambda expr: web_page.runJavaScript(
            f"if(window.setExpression) window.setExpression('{expr}');"))
    bridge.status_signal.connect(orders_win.handle_robot_status)
    bridge.odom_signal.connect(orders_win.update_robot_position)
    orders_win.dispatch_signal.connect(bridge.dispatch_to_tables)
    bridge.start()
    # ──────────────────────────────────────────────────────────

    # ─── FACE EMOTION REACTIONS ───────────────────────────────
    _last_expr = ["idle"]

    def _set_face(expr: str):
        if _last_expr[0] != expr:
            web_page.runJavaScript(f"if(window.setExpression) window.setExpression('{expr}');")
            _last_expr[0] = expr

    def _on_navigating(status: str):
        if status.startswith("navigating:"):
            # Set expression to think while moving
            _set_face('think')
            _idle_timer.stop()
            _personality_timer.stop()

    bridge.status_signal.connect(_on_navigating)

    def _on_arrived(status: str):
        if status.startswith("arrived:"):
            _set_face(random.choice(["happy", "excited"]))
            QTimer.singleShot(5000, lambda: (_idle_timer.start(), _personality_timer.start()))

    bridge.status_signal.connect(_on_arrived)

    def _on_done(status: str):
        if status == "done":
            _set_face('love')
            _idle_timer.start()
            _personality_timer.start()

    bridge.status_signal.connect(_on_done)
    # ──────────────────────────────────────────────────────────

    # ─── IDLE TIMEOUT (SAD -> CRY) ────────────────────────────
    _idle_timer = QTimer()
    _idle_timer.setInterval(45_000)  # 45 seconds
    _idle_cry_step = [0]

    def _on_idle_timeout():
        if _idle_cry_step[0] == 0:
            web_page.runJavaScript("if(window.setExpression) window.setExpression('sad');")
            _idle_cry_step[0] = 1
            _idle_timer.setInterval(4_000)
            _idle_timer.start()
        elif _idle_cry_step[0] == 1:
            web_page.runJavaScript("if(window.setExpression) window.setExpression('cry');")
            _idle_cry_step[0] = 2
            _idle_timer.setInterval(6_000)
            _idle_timer.start()
        else:
            web_page.runJavaScript("if(window.setExpression) window.setExpression('idle');")
            _idle_cry_step[0] = 0
            _idle_timer.setInterval(45_000)
            _idle_timer.start()

    _idle_timer.timeout.connect(_on_idle_timeout)
    _idle_timer.setSingleShot(True)
    _idle_timer.start()

    # Reset idle timer whenever a dispatch happens
    orders_win.dispatch_signal.connect(lambda _: (
        _idle_timer.stop(), 
        _idle_cry_step.__setitem__(0,0), 
        _idle_timer.setInterval(45_000), 
        _idle_timer.start()
    ))
    # ──────────────────────────────────────────────────────────

    # ─── RANDOM PERSONALITY EXPRESSIONS ───────────────────────
    _personality_timer = QTimer()

    def _random_expression():
        if stack.currentIndex() == 0:  # only when face is visible
            expr = random.choice(["wink", "think", "love", "look-left", "look-right"])
            web_page.runJavaScript(f"if(window.setExpression) window.setExpression('{expr}');")
        _personality_timer.setInterval(random.randint(20_000, 40_000))
        _personality_timer.start()

    _personality_timer.setSingleShot(True)
    _personality_timer.timeout.connect(_random_expression)
    _personality_timer.setInterval(random.randint(20_000, 40_000))
    _personality_timer.start()
    # ──────────────────────────────────────────────────────────

    orders_win.navigate_to_webview.connect(lambda: stack.setCurrentIndex(0))

    view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
    stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    stack.addWidget(view)
    stack.addWidget(orders_win)

    root = QWidget()
    layout = QVBoxLayout(root)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    layout.addWidget(stack, stretch=1)
    root.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    if settings.app.full_screen:
        root.showFullScreen()
    else:
        root.resize(1024, 768)
        root.show()

    # Clean shutdown
    app.aboutToQuit.connect(bridge.stop)

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
