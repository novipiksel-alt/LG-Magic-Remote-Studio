"""Qt kontrole koje ponovo prevode originalni tekst bez ponovne HID veze."""
from pathlib import Path

from PySide6 import QtWidgets as W
from PySide6.QtCore import QLibraryInfo, QTranslator

from . import i18n


class _Tips:
    def setToolTip(self, text):
        self.source_tooltip = text
        super().setToolTip(i18n.tr(text))

    def setAccessibleName(self, text):
        self.source_accessible = text
        super().setAccessibleName(i18n.tr(text))

    def refresh_text(self):
        if hasattr(self, "source_tooltip"):
            super().setToolTip(i18n.tr(self.source_tooltip))
        if hasattr(self, "source_accessible"):
            super().setAccessibleName(i18n.tr(self.source_accessible))


class _Text(_Tips):
    def __init__(self, text="", *args, **kwargs):
        super().__init__("", *args, **kwargs)
        self.setText(text)

    def setText(self, text):
        self.source_text = text
        super().setText(i18n.tr(text))

    def refresh_text(self):
        super().refresh_text()
        super().setText(i18n.tr(self.source_text))


class QLabel(_Text, W.QLabel):
    pass


class QPushButton(_Text, W.QPushButton):
    pass


class QCheckBox(_Text, W.QCheckBox):
    pass


class QWidget(_Tips, W.QWidget):
    pass


class QPlainTextEdit(W.QPlainTextEdit):
    def __init__(self, text="", *args, **kwargs):
        super().__init__("", *args, **kwargs)
        self.setPlainText(text)

    def setPlainText(self, text):
        self.source_text = text
        super().setPlainText(i18n.tr(text))

    def refresh_text(self):
        if getattr(self, "source_text", ""):
            super().setPlainText(i18n.tr(self.source_text))


class QComboBox(_Tips, W.QComboBox):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.source_items = []

    def addItem(self, text, *args):
        self.source_items.append(text)
        return super().addItem(i18n.tr(text), *args)

    def addItems(self, texts):
        for text in texts:
            self.addItem(text)

    def refresh_text(self):
        super().refresh_text()
        for index, text in enumerate(self.source_items):
            self.setItemText(index, i18n.tr(text))


class QTabWidget(W.QTabWidget):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.source_tabs = {}

    def addTab(self, widget, title):
        self.source_tabs[widget] = title
        return super().addTab(widget, i18n.tr(title))

    def refresh_text(self):
        for widget, title in self.source_tabs.items():
            self.setTabText(self.indexOf(widget), i18n.tr(title))


class QFormLayout(W.QFormLayout):
    def addRow(self, *args):
        if isinstance(args[0], str):
            args = (QLabel(args[0]), *args[1:])
        return super().addRow(*args)


class QInputDialog(W.QInputDialog):
    @staticmethod
    def getText(parent, title, label, *args, **kwargs):
        return W.QInputDialog.getText(parent, i18n.tr(title), i18n.tr(label), *args, **kwargs)

    @staticmethod
    def getItem(parent, title, label, items, *args, **kwargs):
        localized = [i18n.tr(item) for item in items]
        selection, ok = W.QInputDialog.getItem(parent, i18n.tr(title), i18n.tr(label), localized, *args, **kwargs)
        return items[localized.index(selection)] if ok and selection in localized else selection, ok


class QFileDialog(W.QFileDialog):
    @staticmethod
    def getSaveFileName(parent, title, path, filter, *args, **kwargs):
        options = kwargs.pop("options", W.QFileDialog.Option(0)) | W.QFileDialog.DontUseNativeDialog
        return W.QFileDialog.getSaveFileName(parent, i18n.tr(title), path, i18n.tr(filter), *args,
                                             options=options, **kwargs)


class QMessageBox(W.QMessageBox):
    @staticmethod
    def question(parent, title, text, *args, **kwargs):
        return W.QMessageBox.question(parent, i18n.tr(title), i18n.tr(text), *args, **kwargs)


def install_translators(app, language):
    i18n.set_language(language)
    for translator in getattr(app, "_studio_translators", ()):
        app.removeTranslator(translator)
        translator.deleteLater()

    name = f"qtbase_{i18n.current}"
    translator = QTranslator(app)
    directories = (
        Path(__file__).with_name("locales"),
        QLibraryInfo.path(QLibraryInfo.TranslationsPath),
        "/usr/share/qt6/translations",
    )
    for directory in directories:
        if translator.load(name, str(directory)):
            app._studio_translators = (translator,)
            app.installTranslator(translator)
            return
    app._studio_translators = ()
    translator.deleteLater()
