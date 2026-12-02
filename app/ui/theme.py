"""Modern dark studio theme stylesheet for Sequence Frame Player."""

from __future__ import annotations

DARK_STUDIO_QSS = """
QMainWindow, QDialog {
    background-color: #121418;
    color: #E5E7EB;
    font-family: "SF Pro Text", "PingFang SC", "Helvetica Neue", "Microsoft YaHei", sans-serif;
    font-size: 12px;
}

QWidget {
    color: #E5E7EB;
}

QMenuBar {
    background-color: #171A20;
    color: #D1D5DB;
    border-bottom: 1px solid #262B36;
    padding: 2px 6px;
}
QMenuBar::item {
    background: transparent;
    padding: 5px 10px;
    border-radius: 4px;
}
QMenuBar::item:selected {
    background-color: #262C38;
}

QMenu {
    background-color: #1C2029;
    color: #E5E7EB;
    border: 1px solid #2E3442;
    border-radius: 6px;
    padding: 4px;
}
QMenu::item {
    padding: 6px 22px 6px 12px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #2E6CF6;
    color: #FFFFFF;
}
QMenu::separator {
    height: 1px;
    background: #2C313E;
    margin: 4px 8px;
}

QToolBar {
    background-color: #171A20;
    border-bottom: 1px solid #252A35;
    spacing: 6px;
    padding: 6px 10px;
}

QStatusBar {
    background-color: #14171D;
    color: #9CA3AF;
    border-top: 1px solid #232833;
    font-size: 11px;
}

QScrollArea, QWidget#InspectorContent {
    background-color: #161920;
    border: none;
}

QFrame#InspectorContainer {
    background-color: #161920;
    border-left: 1px solid #252A35;
}

QFrame#CardFrame {
    background-color: #1D212B;
    border: 1px solid #2A303E;
    border-radius: 8px;
}

QLabel#SectionTitle {
    color: #93C5FD;
    font-size: 12px;
    font-weight: 600;
    letter-spacing: 0.3px;
}

QLabel#MutedLabel {
    color: #9CA3AF;
    font-size: 11px;
}

QLabel#WarningBadge {
    color: #FBBF24;
    background-color: #3B2F14;
    border: 1px solid #78591C;
    border-radius: 4px;
    padding: 3px 6px;
    font-size: 11px;
}

QLabel#InfoBadge {
    color: #34D399;
    background-color: #133128;
    border: 1px solid #1E5A47;
    border-radius: 4px;
    padding: 3px 6px;
    font-size: 11px;
}

QPushButton {
    background-color: #252A36;
    color: #E5E7EB;
    border: 1px solid #343B4C;
    border-radius: 6px;
    padding: 5px 10px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #2F3646;
    border-color: #475168;
}
QPushButton:pressed {
    background-color: #1F2430;
}
QPushButton:checked {
    background-color: #1E3A5F;
    border-color: #3B82F6;
    color: #BFDBFE;
}
QPushButton:disabled {
    background-color: #1B1F28;
    color: #5C6475;
    border-color: #252A35;
}

QPushButton#PrimaryButton {
    background-color: #2563EB;
    border: 1px solid #3B82F6;
    color: #FFFFFF;
    font-weight: 600;
    padding: 8px 14px;
}
QPushButton#PrimaryButton:hover {
    background-color: #3B82F6;
}
QPushButton#PrimaryButton:pressed {
    background-color: #1D4ED8;
}
QPushButton#PrimaryButton:disabled {
    background-color: #1E293B;
    border-color: #334155;
    color: #64748B;
}

QPushButton#DangerButton {
    background-color: #7F1D1D;
    border: 1px solid #B91C1C;
    color: #FEE2E2;
}
QPushButton#DangerButton:hover {
    background-color: #991B1B;
}

QPushButton#ChipButton {
    background-color: #222733;
    border: 1px solid #32394A;
    border-radius: 5px;
    padding: 3px 6px;
    font-size: 11px;
    min-width: 28px;
}
QPushButton#ChipButton:hover {
    background-color: #2C3344;
    border-color: #4B556B;
}
QPushButton#ChipButton:checked {
    background-color: #1D4ED8;
    border-color: #60A5FA;
    color: #FFFFFF;
}

QPushButton#TransportButton {
    background-color: #222733;
    border: 1px solid #32394A;
    border-radius: 6px;
    padding: 5px 10px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#TransportButton:hover {
    background-color: #2F3646;
}
QPushButton#PlayButton {
    background-color: #2563EB;
    border: 1px solid #60A5FA;
    border-radius: 6px;
    color: #FFFFFF;
    padding: 5px 16px;
    font-size: 13px;
    font-weight: 700;
}
QPushButton#PlayButton:hover {
    background-color: #3B82F6;
}

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {
    background-color: #14171E;
    color: #F3F4F6;
    border: 1px solid #313847;
    border-radius: 5px;
    padding: 4px 7px;
    selection-background-color: #2563EB;
}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QLineEdit:hover {
    border-color: #4B556B;
}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {
    border-color: #3B82F6;
}
QComboBox::drop-down {
    border: none;
    width: 20px;
}
QComboBox QAbstractItemView {
    background-color: #1C2029;
    color: #E5E7EB;
    border: 1px solid #343C4E;
    selection-background-color: #2563EB;
}

QCheckBox {
    spacing: 6px;
    color: #D1D5DB;
}
QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid #454E62;
    background-color: #14171E;
}
QCheckBox::indicator:checked {
    background-color: #2563EB;
    border-color: #60A5FA;
}

QSlider::groove:horizontal {
    height: 4px;
    background: #2A303E;
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: #3B82F6;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: #E5E7EB;
    border: 1px solid #3B82F6;
    width: 12px;
    height: 12px;
    margin: -4px 0;
    border-radius: 6px;
}

QProgressBar {
    background-color: #14171E;
    border: 1px solid #2D3443;
    border-radius: 6px;
    text-align: center;
    color: #F3F4F6;
    font-weight: 600;
    min-height: 20px;
}
QProgressBar::chunk {
    background-color: #2563EB;
    border-radius: 5px;
}

QPlainTextEdit {
    background-color: #0E1015;
    color: #9CA3AF;
    border: 1px solid #262C38;
    border-radius: 6px;
    font-family: "SF Mono", "Menlo", "Consolas", monospace;
    font-size: 11px;
}

QScrollBar:vertical {
    background: #14171E;
    width: 8px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #303747;
    border-radius: 4px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #465068;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
"""
