import json
import sys
from datetime import datetime

from PySide6.QtCore import QSize, QSortFilterProxyModel, Qt, QThread, QUrl, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QFont,
    QIcon,
    QKeySequence,
    QStandardItem,
    QStandardItemModel,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStyleFactory,
    QTabBar,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from extractor import Cancelled, Extractor
from main import CLAIMS_FILE, DOCUMENTS_DIR, RESULTS_FILE, load_api_key, load_csv, run_pipeline
from paths import BASE_DIR

TITLE = "Expense Review"
ICONS_DIR = BASE_DIR / "icons"
REVIEWS_FILE = BASE_DIR / "reviews.json"
HEADERS = [
    "ID",
    "EMPLOYEE",
    "SUBMITTED",
    "DESCRIPTION",
    "CATEGORY",
    "CLAIMED EUR",
    "DOCUMENT EUR",
    "DECISION",
    "REASON",
    "FILE",
]
DECISION_COLUMN = HEADERS.index("DECISION")
REASON_COLUMN = HEADERS.index("REASON")
FILE_COLUMN = HEADERS.index("FILE")
TABS = [
    ("All", None),
    ("Approved", "APPROVED"),
    ("Rejected", "REJECTED"),
    ("Manual review", "MANUAL_REVIEW"),
]
CATEGORIES = ["meal", "transport", "accommodation", "equipment", "software", "services", "other"]
COLORS = {"APPROVED": "#1b7a35", "REJECTED": "#b3261e", "MANUAL_REVIEW": "#9a5b00"}
ROW_ROLE = Qt.ItemDataRole.UserRole
SORT_ROLE = Qt.ItemDataRole.UserRole + 1

STYLE = """
QMainWindow, QWidget#content { background: white; }
QMenuBar, QStatusBar { background: #f0eeee; }
QTableView { gridline-color: #9a9a9a; border: 1px solid #828790; background: white; }
QTableView::item:selected { background: #cce4f7; color: black; }
QLineEdit, QComboBox { padding: 5px; }
QToolButton { border: none; padding: 5px 8px; }
QToolButton:hover { background: #e5f1fb; }
QToolButton:pressed { background: #cce4f7; }
QFrame#details { background: #f7f7f7; border: 1px solid #c8c8c8; }
"""


def load_icon(name):
    return QIcon(str(ICONS_DIR / name))


def load_reviews():
    if not REVIEWS_FILE.exists():
        return {}
    return json.loads(REVIEWS_FILE.read_text(encoding="utf-8"))


def save_reviews(reviews):
    REVIEWS_FILE.write_text(json.dumps(reviews, indent=2), encoding="utf-8")


class PipelineThread(QThread):
    progress = Signal(int, int, str)
    completed = Signal(int, int)
    failed = Signal(str)
    stopped = Signal()

    def __init__(self, api_key):
        super().__init__()
        self.extractor = Extractor(api_key, use_cache=False)

    def run(self):
        try:
            total, failed = run_pipeline(self.extractor, self.progress.emit)
            self.completed.emit(total, failed)
        except Cancelled:
            self.stopped.emit()
        except Exception as error:
            self.failed.emit(str(error))

    def cancel(self):
        self.extractor.cancelled.set()


def decision_text(claim):
    text = claim["decision"].replace("_", " ")
    return f"{text} *" if claim["decision"] != claim["original"] else text


class ClaimFilter(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.decision = None
        self.category = None
        self.text = ""
        self.setSortRole(SORT_ROLE)

    def update_filter(self, decision, category, text):
        self.decision = decision
        self.category = category
        self.text = text.strip().lower()
        self.invalidate()

    def filterAcceptsRow(self, row, parent):
        claim = self.sourceModel().item(row, 0).data(ROW_ROLE)
        return self.matches(claim) and self.decision in (None, claim["decision"])

    def matches(self, claim):
        if self.category and claim["category"] != self.category:
            return False
        return self.text in " ".join(claim.values()).lower()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.claims = []
        self.worker = None
        self.setWindowTitle(TITLE)
        self.setWindowIcon(load_icon("app.ico"))
        self.resize(1400, 760)
        self.setMinimumSize(1150, 520)

        self.create_actions()
        self.create_table()

        content = QWidget(objectName="content")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(0)
        layout.addLayout(self.create_toolbar())
        layout.addSpacing(12)
        layout.addWidget(self.tabs)
        layout.addWidget(self.table, 1)
        layout.addSpacing(10)
        layout.addWidget(self.create_details())
        self.setCentralWidget(content)
        self.create_status_bar()
        self.load_results()

    def create_actions(self):
        self.regenerate_action = QAction(load_icon("refresh.svg"), "Regenerate", self)
        self.regenerate_action.setShortcut(QKeySequence("F5"))
        self.regenerate_action.setToolTip("Process all documents again (F5)")
        self.regenerate_action.triggered.connect(self.regenerate)

        self.open_action = QAction(load_icon("file-document-outline.svg"), "Open document", self)
        self.open_action.setShortcut(QKeySequence("Ctrl+O"))
        self.open_action.setToolTip("Open the PDF of the selected claim (Ctrl+O)")
        self.open_action.triggered.connect(self.open_document)

        self.export_action = QAction(load_icon("table-large.svg"), "Open results.csv", self)
        self.export_action.setToolTip("Open the results file")
        self.export_action.triggered.connect(lambda: self.open_file(RESULTS_FILE))

        search_action = QAction("Search", self)
        search_action.setShortcut(QKeySequence("Ctrl+F"))
        search_action.triggered.connect(lambda: self.search.setFocus())

        exit_action = QAction("Exit", self)
        exit_action.triggered.connect(self.close)

        file_menu = self.menuBar().addMenu("File")
        file_menu.addActions([self.regenerate_action, self.open_action, self.export_action])
        file_menu.addSeparator()
        file_menu.addAction(exit_action)
        edit_menu = self.menuBar().addMenu("Edit")
        edit_menu.addAction(search_action)
        edit_menu.addAction("Clear filters", self.clear_filters)

    def create_toolbar(self):
        toolbar = QHBoxLayout()
        for action in (self.regenerate_action, self.open_action, self.export_action):
            button = QToolButton()
            button.setDefaultAction(action)
            button.setIconSize(QSize(24, 24))
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            toolbar.addWidget(button)
        toolbar.addStretch()

        self.category = QComboBox()
        self.category.addItem("All categories", None)
        for category in CATEGORIES:
            self.category.addItem(category.capitalize(), category)
        self.category.currentIndexChanged.connect(self.apply_filters)
        toolbar.addWidget(self.category)
        toolbar.addSpacing(8)

        self.search = QLineEdit(placeholderText="Search by employee, description, reason...")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(load_icon("magnify.svg"), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setFixedWidth(300)
        self.search.textChanged.connect(self.apply_filters)
        toolbar.addWidget(self.search)
        return toolbar

    def create_table(self):
        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        for name, _ in TABS:
            self.tabs.addTab(name)
        self.tabs.currentChanged.connect(self.apply_filters)

        self.model = QStandardItemModel(0, len(HEADERS))
        self.filter = ClaimFilter()
        self.filter.setSourceModel(self.model)

        self.table = QTableView()
        self.table.setModel(self.filter)
        self.table.setSortingEnabled(True)
        self.table.setMouseTracking(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.table.selectionModel().selectionChanged.connect(self.show_details)
        self.table.clicked.connect(self.cell_clicked)
        self.table.entered.connect(self.cell_entered)
        self.table.doubleClicked.connect(self.cell_double_clicked)

    def create_details(self):
        self.details_title = QLabel()
        self.details_title.setStyleSheet("font-weight: bold;")
        self.details_text = QLabel()
        for label in (self.details_title, self.details_text):
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.approve_button = QPushButton("Approve")
        self.approve_button.clicked.connect(lambda: self.change_decision("APPROVED"))
        self.reject_button = QPushButton("Reject")
        self.reject_button.clicked.connect(lambda: self.change_decision("REJECTED"))
        self.undo_button = QPushButton("Undo")
        self.undo_button.setToolTip("Go back to the original decision")
        self.undo_button.clicked.connect(lambda: self.change_decision(None))
        self.open_button = QPushButton("Open document")
        self.open_button.clicked.connect(self.open_document)

        text = QVBoxLayout()
        text.addWidget(self.details_title)
        text.addWidget(self.details_text, 1, Qt.AlignmentFlag.AlignTop)

        details = QFrame(objectName="details")
        details.setFixedHeight(96)
        layout = QHBoxLayout(details)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.addLayout(text, 1)
        for button in (self.approve_button, self.reject_button, self.undo_button, self.open_button):
            button.setMinimumSize(90, 30)
            layout.addWidget(button)
        self.open_button.setMinimumWidth(120)
        return details

    def create_status_bar(self):
        self.count_label = QLabel()
        self.progress_label = QLabel()
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(220)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.cancel)
        self.updated_label = QLabel()

        self.statusBar().addWidget(self.count_label)
        for widget in (self.progress_label, self.progress_bar, self.cancel_button, self.updated_label):
            self.statusBar().addPermanentWidget(widget)
        self.set_running(False)

    def load_results(self):
        self.claims = []
        self.updated_label.clear()
        if RESULTS_FILE.exists():
            results = {row["id"]: row for row in load_csv(RESULTS_FILE)}
            reviews = load_reviews()
            for claim in load_csv(CLAIMS_FILE):
                if claim["id"] in results:
                    result = results[claim["id"]]
                    self.claims.append(
                        {
                            **claim,
                            **result,
                            "claimed": claim["amount_eur"],
                            "original": result["decision"],
                            "decision": reviews.get(claim["id"], result["decision"]),
                        }
                    )
            updated = datetime.fromtimestamp(RESULTS_FILE.stat().st_mtime)
            self.updated_label.setText(f"Last updated {updated:%H:%M %d-%b-%Y}")

        header = self.table.horizontalHeader()
        sorting = max(header.sortIndicatorSection(), 0), header.sortIndicatorOrder()
        if not self.model.rowCount():
            sorting = 0, Qt.SortOrder.AscendingOrder
        self.model.clear()
        self.model.setHorizontalHeaderLabels(HEADERS)
        for claim in self.claims:
            self.model.appendRow(self.create_row(claim))
        self.export_action.setEnabled(RESULTS_FILE.exists())

        for column, width in enumerate((40, 75, 85, 230, 105, 95, 105, 130, 0, 130)):
            self.table.setColumnWidth(column, width)
        header.setSectionResizeMode(REASON_COLUMN, QHeaderView.ResizeMode.Stretch)
        self.table.sortByColumn(*sorting)
        self.apply_filters()

    def create_row(self, claim):
        values = [
            (claim["id"], int(claim["id"])),
            (claim["employee"], claim["employee"]),
            (claim["submitted_date"], claim["submitted_date"]),
            (claim["description"], claim["description"].lower()),
            (claim["category"], claim["category"]),
            (claim["claimed"], float(claim["claimed"])),
            (claim["amount_eur"], float(claim["amount_eur"])),
            (decision_text(claim), claim["decision"]),
            (claim["reasoning"], claim["reasoning"].lower()),
            (claim["document"], claim["document"]),
        ]
        items = []
        for text, sort_value in values:
            item = QStandardItem(text)
            item.setData(claim, ROW_ROLE)
            item.setData(sort_value, SORT_ROLE)
            items.append(item)

        items[REASON_COLUMN].setToolTip(claim["reasoning"])
        items[DECISION_COLUMN].setForeground(QColor(COLORS[claim["decision"]]))
        bold = QFont(self.font())
        bold.setBold(True)
        items[DECISION_COLUMN].setFont(bold)

        link = QFont(self.font())
        link.setUnderline(True)
        items[FILE_COLUMN].setForeground(QColor("#0066cc"))
        items[FILE_COLUMN].setFont(link)
        items[FILE_COLUMN].setToolTip("Click to open the document")
        return items

    def apply_filters(self):
        decision = TABS[self.tabs.currentIndex()][1]
        self.filter.update_filter(decision, self.category.currentData(), self.search.text())

        matching = [claim for claim in self.claims if self.filter.matches(claim)]
        for index, (name, value) in enumerate(TABS):
            count = sum(value in (None, claim["decision"]) for claim in matching)
            self.tabs.setTabText(index, f"{name} ({count})")
        self.count_label.setText(f"{self.filter.rowCount()} of {len(self.claims)} claims")

        if self.filter.rowCount() and not self.table.selectionModel().hasSelection():
            self.table.selectRow(0)
        self.show_details()

    def clear_filters(self):
        self.search.clear()
        self.category.setCurrentIndex(0)
        self.tabs.setCurrentIndex(0)

    def selected_claim(self):
        rows = self.table.selectionModel().selectedRows()
        return rows[0].data(ROW_ROLE) if rows else None

    def show_details(self):
        claim = self.selected_claim()
        self.open_action.setEnabled(claim is not None)
        self.open_button.setEnabled(claim is not None)
        self.approve_button.setEnabled(claim is not None and claim["decision"] != "APPROVED")
        self.reject_button.setEnabled(claim is not None and claim["decision"] != "REJECTED")
        self.undo_button.setEnabled(claim is not None and claim["decision"] != claim["original"])
        if claim:
            decision = claim["decision"].replace("_", " ")
            self.details_title.setText(
                f"Claim {claim['id']}  |  {claim['employee']}  |  {claim['description']}  |  {decision}"
            )
            reasoning = claim["reasoning"]
            if claim["decision"] != claim["original"]:
                reasoning = f"Changed by reviewer from {claim['original'].replace('_', ' ')}. {reasoning}"
            self.details_text.setText(reasoning)
        elif self.claims:
            self.details_title.setText("No matching claims")
            self.details_text.setText("Try a different search or choose Edit > Clear filters.")
        else:
            self.details_title.setText("No results yet")
            self.details_text.setText("Click Regenerate to process the documents.")

    def change_decision(self, decision):
        claim = self.selected_claim()
        row = self.table.currentIndex().row()
        reviews = load_reviews()
        if decision in (None, claim["original"]):
            reviews.pop(claim["id"], None)
        else:
            reviews[claim["id"]] = decision
        try:
            save_reviews(reviews)
        except OSError as error:
            QMessageBox.warning(self, TITLE, f"The decision could not be saved.\n\n{error}")
            return
        self.load_results()
        self.select_claim(claim["id"], row)

    def select_claim(self, claim_id, fallback_row):
        for row in range(self.filter.rowCount()):
            if self.filter.index(row, 0).data() == claim_id:
                self.table.selectRow(row)
                return
        if self.filter.rowCount():
            self.table.selectRow(min(fallback_row, self.filter.rowCount() - 1))

    def cell_clicked(self, index):
        if index.column() == FILE_COLUMN:
            self.open_document()

    def cell_double_clicked(self, index):
        if index.column() != FILE_COLUMN:
            self.open_document()

    def cell_entered(self, index):
        if index.column() == FILE_COLUMN:
            self.table.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.table.viewport().unsetCursor()

    def open_document(self):
        claim = self.selected_claim()
        if claim:
            self.open_file(DOCUMENTS_DIR / claim["document"])

    def open_file(self, path):
        if not path.exists():
            QMessageBox.warning(self, TITLE, f"{path.name} was not found.")
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.warning(self, TITLE, f"{path.name} could not be opened.")

    def regenerate(self):
        answer = QMessageBox.question(
            self,
            "Regenerate results",
            "Process all documents again? This takes a few minutes and replaces the current results. "
            "Decisions changed by hand are kept.",
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.start_pipeline()

    def start_pipeline(self):
        try:
            if RESULTS_FILE.exists():
                RESULTS_FILE.open("a").close()
            self.worker = PipelineThread(load_api_key())
        except PermissionError:
            QMessageBox.warning(self, TITLE, "results.csv is open in another program. Close it and try again.")
            return
        except RuntimeError as error:
            QMessageBox.warning(self, TITLE, str(error))
            return

        self.worker.progress.connect(self.show_progress)
        self.worker.completed.connect(self.pipeline_completed)
        self.worker.failed.connect(self.pipeline_failed)
        self.worker.stopped.connect(lambda: self.statusBar().showMessage("Cancelled", 4000))
        self.worker.finished.connect(lambda: self.set_running(False))
        self.progress_label.setText("Starting...")
        self.progress_bar.setValue(0)
        self.set_running(True)
        self.worker.start()

    def show_progress(self, number, total, name):
        self.progress_bar.setMaximum(total)
        self.progress_bar.setValue(number - 1)
        if self.cancel_button.isEnabled():
            self.progress_label.setText(f"Processing {number} of {total}: {name}")

    def pipeline_completed(self, total, failed):
        self.load_results()
        if failed:
            QMessageBox.warning(
                self, TITLE, f"{failed} of {total} documents could not be processed and were sent to manual review."
            )
        else:
            self.statusBar().showMessage(f"All {total} documents processed", 5000)

    def pipeline_failed(self, message):
        QMessageBox.critical(self, TITLE, f"The results were not changed.\n\n{message}")

    def cancel(self):
        self.worker.cancel()
        self.cancel_button.setEnabled(False)
        self.progress_label.setText("Cancelling...")

    def set_running(self, running):
        self.regenerate_action.setEnabled(not running)
        self.cancel_button.setEnabled(True)
        for widget in (self.progress_label, self.progress_bar, self.cancel_button):
            widget.setVisible(running)
        self.updated_label.setVisible(not running)

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            self.cancel()
            self.hide()
            self.worker.wait()
        event.accept()


def main():
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("expense.review")
    app = QApplication(sys.argv)
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    if "windowsvista" in QStyleFactory.keys():
        app.setStyle("windowsvista")
    app.setStyleSheet(STYLE)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
