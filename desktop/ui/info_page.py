"""Pages for features that are scheduled for a later phase.

They state plainly what exists today and what is planned, instead of
showing controls that would do nothing.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout

from desktop.i18n import tr, tr_message
from desktop.ui.page import Page


class PlannedFeaturePage(Page):
    def __init__(self, title: str, subtitle: str, phase: str, planned: list[str], note: str) -> None:
        super().__init__(title, subtitle)
        chip = QLabel(tr("Planned · {phase}", phase=phase))
        chip.setObjectName("ChipWarning")
        self.header.addWidget(chip, 0, Qt.AlignmentFlag.AlignTop)

        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(8)
        heading = QLabel(tr("Not available in this version"))
        heading.setObjectName("SectionTitle")
        layout.addWidget(heading)
        body = QLabel(note)
        body.setObjectName("Muted")
        body.setWordWrap(True)
        layout.addWidget(body)
        layout.addSpacing(6)
        what = QLabel(tr("What this page will provide:"))
        layout.addWidget(what)
        for line in planned:
            entry = QLabel(f"•  {line}")
            entry.setObjectName("Muted")
            entry.setWordWrap(True)
            layout.addWidget(entry)
        self.root.addWidget(card)
        self.root.addStretch()
