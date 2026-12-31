"""Shared VFX toolbar for the scene effects page."""
from PySide6.QtWidgets import QWidget, QHBoxLayout, QPushButton


class VfxWorkbenchToolbar(QWidget):
    def __init__(self, get_project_dir, parent=None):
        super().__init__(parent)
        self.get_project_dir = get_project_dir
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.bake = QPushButton("⚡ 烘焙 BC7 贴图")
        self.bake.clicked.connect(self.open_baker)
        layout.addWidget(self.bake)
        layout.addStretch()

    def open_baker(self):
        from .workbench_page import show_bc_bake
        show_bc_bake(self, self.get_project_dir())
