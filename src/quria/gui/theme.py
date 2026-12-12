"""Dark-slate + Priconne Gold/Pink QSS theme for Quria Texture Studio."""

from __future__ import annotations

COLOR_BG = "#11151E"
COLOR_SURFACE = "#18202D"
COLOR_SURFACE_ALT = "#1E2737"
COLOR_BORDER = "#2B364B"
COLOR_TEXT = "#EAEFF8"
COLOR_MUTED = "#94A3BC"
COLOR_GOLD = "#F4C86A"
COLOR_PINK = "#F576AE"
COLOR_GREEN = "#6EE7B7"
COLOR_AMBER = "#FBBF24"
COLOR_RED = "#FCA5A5"

QURIA_STYLESHEET = f"""
QMainWindow, QWidget {{
    background-color: {COLOR_BG};
    color: {COLOR_TEXT};
    font-family: "Segoe UI", "Inter", system-ui, sans-serif;
    font-size: 12px;
}}

QFrame#HeaderBar {{
    background-color: {COLOR_SURFACE};
    border-bottom: 1px solid {COLOR_BORDER};
}}

QLabel#BrandTitle {{
    font-size: 16px;
    font-weight: 700;
    color: {COLOR_GOLD};
}}

QLabel#BrandSubtitle {{
    font-size: 11px;
    color: {COLOR_PINK};
    font-weight: 600;
}}

QGroupBox {{
    background-color: {COLOR_SURFACE};
    border: 1px solid {COLOR_BORDER};
    border-radius: 8px;
    margin-top: 10px;
    padding: 10px 8px 8px 8px;
    font-weight: 600;
    color: {COLOR_GOLD};
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
}}

QLineEdit, QPlainTextEdit {{
    background-color: #131924;
    color: {COLOR_TEXT};
    border: 1px solid {COLOR_BORDER};
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: #3D2B4C;
}}

QLineEdit:focus, QPlainTextEdit:focus {{
    border-color: {COLOR_GOLD};
}}

QLineEdit#CliStrip {{
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 11px;
    color: {COLOR_GOLD};
    background-color: #0E121A;
}}

QPushButton {{
    background-color: {COLOR_SURFACE_ALT};
    color: {COLOR_TEXT};
    border: 1px solid {COLOR_BORDER};
    border-radius: 6px;
    padding: 6px 11px;
    font-weight: 600;
}}

QPushButton:hover {{
    border-color: {COLOR_GOLD};
    background-color: #253044;
}}

QPushButton:pressed {{
    background-color: #1A2231;
}}

QPushButton:disabled {{
    color: #5C687E;
    border-color: #202838;
    background-color: #141A25;
}}

QPushButton#PrimaryBtn {{
    background-color: #3E2D14;
    border: 1px solid {COLOR_GOLD};
    color: {COLOR_GOLD};
}}

QPushButton#PrimaryBtn:hover {{
    background-color: #523B1A;
}}

QPushButton#PinkBtn {{
    background-color: #411A30;
    border: 1px solid {COLOR_PINK};
    color: #FFD1E6;
}}

QPushButton#PinkBtn:hover {{
    background-color: #582240;
}}

QPushButton#ModeActive {{
    background-color: #3D2D15;
    border: 1px solid {COLOR_GOLD};
    color: {COLOR_GOLD};
    border-radius: 14px;
    padding: 5px 14px;
}}

QPushButton#ModeInactive {{
    background-color: {COLOR_SURFACE_ALT};
    border: 1px solid {COLOR_BORDER};
    color: {COLOR_MUTED};
    border-radius: 14px;
    padding: 5px 14px;
}}

QPushButton#BadgeBtn {{
    background-color: {COLOR_SURFACE_ALT};
    border: 1px solid {COLOR_BORDER};
    border-radius: 12px;
    padding: 4px 10px;
    font-size: 11px;
}}

QPushButton#BadgeBtn[active="true"] {{
    background-color: #352718;
    border-color: {COLOR_GOLD};
    color: {COLOR_GOLD};
}}

QLabel#LockBadge {{
    background-color: #1D2535;
    border: 1px solid #3B4964;
    border-radius: 6px;
    padding: 5px 8px;
    color: #C9D7EE;
    font-size: 11px;
}}

QTableWidget {{
    background-color: #131924;
    alternate-background-color: #171E2C;
    border: 1px solid {COLOR_BORDER};
    border-radius: 6px;
    gridline-color: #212A3B;
    selection-background-color: #2E243B;
    selection-color: #FFFFFF;
}}

QHeaderView::section {{
    background-color: {COLOR_SURFACE};
    color: {COLOR_MUTED};
    padding: 5px 7px;
    border: none;
    border-bottom: 1px solid {COLOR_BORDER};
    font-weight: 600;
}}

QCheckBox {{
    spacing: 6px;
    color: {COLOR_TEXT};
}}

QScrollArea {{
    border: none;
}}

QProgressBar {{
    background-color: #131924;
    border: 1px solid {COLOR_BORDER};
    border-radius: 5px;
    text-align: center;
    height: 14px;
}}

QProgressBar::chunk {{
    background-color: {COLOR_GOLD};
    border-radius: 4px;
}}
"""
