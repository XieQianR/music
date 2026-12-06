"""深色主题：QSS + 调色板。"""
from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

BG = "#121317"
BG_DEEP = "#0C0D11"
CARD = "#1A1C22"
CARD_HOVER = "#22252D"
CARD_ACTIVE = "#2B2F39"
TEXT = "#E9EAEE"
SUB = "#8A8F9B"
ACCENT = "#EC4141"
ACCENT_DIM = "#A62C2C"
BORDER = "#252830"

QSS = f"""
* {{
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif;
    outline: none;
}}
QWidget#Root, QMainWindow {{ background: {BG}; }}
QWidget {{ color: {TEXT}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}

QFrame#TopBar {{
    background: {BG};
    border-bottom: 1px solid {BORDER};
}}
QLabel#Brand {{
    font-size: 17px; font-weight: 600; color: {TEXT};
    padding-left: 2px;
}}
QLabel#BrandSub {{ color: {SUB}; font-size: 11px; }}
QLabel#Hint {{ color: {SUB}; font-size: 12px; }}
QLabel#SectionTitle {{ color: {TEXT}; font-size: 15px; font-weight: 600; }}
QLabel#StatusLabel {{ color: {SUB}; font-size: 12px; }}
QLabel#TrackTitle {{ font-size: 14px; font-weight: 600; color: {TEXT}; }}
QLabel#TrackArtist {{ font-size: 12px; color: {SUB}; }}
QLabel#TimeLabel {{ font-size: 11px; color: {SUB}; }}
QLabel#LyricTitle {{ color: {SUB}; font-size: 12px; }}

QWidget#Sidebar {{
    background: {BG_DEEP};
    border-right: 1px solid {BORDER};
}}
QPushButton#NavButton {{
    text-align: left;
    padding: 9px 12px;
    border: none;
    border-radius: 8px;
    color: {SUB};
    font-size: 13px;
    background: transparent;
}}
QPushButton#NavButton:hover {{ background: {CARD}; color: {TEXT}; }}
QPushButton#NavButton:checked {{
    background: {CARD_ACTIVE};
    color: {TEXT};
    font-weight: 600;
}}

QLineEdit#SearchBox {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 15px;
    padding: 6px 14px;
    color: {TEXT};
    selection-background-color: {ACCENT};
}}
QLineEdit#SearchBox:focus {{ border: 1px solid {ACCENT_DIM}; }}
QLineEdit, QComboBox {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 5px 10px;
    color: {TEXT};
}}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{
    background: {CARD};
    border: 1px solid {BORDER};
    selection-background-color: {ACCENT};
    color: {TEXT};
    padding: 4px;
}}

QPushButton {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 14px;
    color: {TEXT};
    font-size: 13px;
}}
QPushButton:hover {{ background: {CARD_HOVER}; }}
QPushButton:pressed {{ background: {CARD_ACTIVE}; }}
QPushButton#GhostButton {{
    background: transparent; border: 1px solid {BORDER}; color: {SUB};
}}
QPushButton#GhostButton:hover {{ color: {TEXT}; border-color: {SUB}; }}
QPushButton#IconButton {{
    background: transparent; border: none; padding: 4px; border-radius: 6px;
}}
QPushButton#IconButton:hover {{ background: {CARD_HOVER}; }}
QPushButton#IconButton:checked {{ background: {CARD_ACTIVE}; }}
QPushButton#PlayButton {{
    background: {ACCENT};
    border: none;
    border-radius: 21px;
    padding: 0px;
}}
QPushButton#PlayButton:hover {{ background: #FF5252; }}

QTableView, QTableWidget {{
    background: {BG};
    border: none;
    gridline-color: transparent;
    selection-background-color: {CARD_ACTIVE};
    selection-color: {TEXT};
    alternate-background-color: {BG};
}}
QTableView::item, QTableWidget::item {{ padding: 6px 8px; border: none; }}
QTableView::item:hover, QTableWidget::item:hover {{ background: {CARD}; }}
QHeaderView::section {{
    background: {BG};
    color: {SUB};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 8px;
    font-size: 12px;
}}
QTableCornerButton::section {{ background: {BG}; border: none; }}

QDialog {{ background: {BG}; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 8px; top: -1px; }}
QTabBar::tab {{
    background: transparent;
    color: {SUB};
    padding: 7px 16px;
    border: none;
    font-size: 13px;
}}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QPlainTextEdit, QTextEdit {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px;
    color: {TEXT};
    selection-background-color: {ACCENT_DIM};
}}

QListWidget {{ background: transparent; border: none; }}
QListWidget#SettingsList {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 4px;
}}
QListWidget#SettingsList::item {{
    color: {TEXT};
    padding: 6px 8px;
    border-radius: 6px;
}}
QListWidget#SettingsList::item:selected {{
    background: {CARD_ACTIVE};
    color: {TEXT};
}}
QListWidget#LyricList::item {{
    color: {SUB};
    padding: 5px 6px;
    border: none;
}}
QListWidget#LyricList::item:selected {{
    background: transparent;
    color: {ACCENT};
    font-weight: 600;
}}

QFrame#PlayerBar {{
    background: {BG_DEEP};
    border-top: 1px solid {BORDER};
}}
QFrame#LyricPane {{
    background: {BG_DEEP};
    border-left: 1px solid {BORDER};
}}
QFrame#PageBar {{ background: transparent; }}
QFrame#Card {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}

QSlider::groove:horizontal {{
    height: 4px;
    background: {CARD_ACTIVE};
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {ACCENT};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: {TEXT};
    width: 11px;
    height: 11px;
    margin: -4px 0;
    border-radius: 5px;
}}
QSlider::handle:horizontal:hover {{ background: #FFFFFF; }}

QScrollBar:vertical {{
    background: transparent; width: 9px; margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {CARD_ACTIVE}; border-radius: 4px; min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: #3A3F4B; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ height: 9px; background: transparent; }}
QScrollBar::handle:horizontal {{
    background: {CARD_ACTIVE}; border-radius: 4px; min-width: 30px;
}}

QProgressBar {{
    background: {CARD}; border: none; border-radius: 4px;
    height: 8px; text-align: center; color: {SUB}; font-size: 10px;
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}

QMenu {{
    background: {CARD};
    border: 1px solid {BORDER};
    padding: 4px;
    color: {TEXT};
}}
QMenu::item {{ padding: 6px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {CARD_ACTIVE}; }}

QToolTip {{
    background: {CARD}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px 8px;
}}
QCheckBox {{ color: {TEXT}; font-size: 13px; }}
QCheckBox::indicator {{
    width: 14px; height: 14px;
    border: 1px solid #4A505C;
    border-radius: 3px;
    background: {CARD};
}}
QCheckBox::indicator:hover {{ border-color: {SUB}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QMessageBox {{ background: {CARD}; }}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(BG))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Base, QColor(CARD))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(BG))
    pal.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Button, QColor(CARD))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(CARD))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(SUB))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(SUB))
    app.setPalette(pal)
    app.setStyleSheet(QSS)
