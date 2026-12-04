"""Tests for the GUI wiring the digest flow depends on."""

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton, QScrollArea

from Backend.config import LLM_DEFAULT_MODELS, load_config, save_config


@pytest.fixture(autouse=True)
def _reset_runtime_model():
    """Keep the runtime model from leaking between tests."""
    from Backend import digest_generator

    digest_generator._runtime_model = None
    yield
    digest_generator._runtime_model = None


@pytest.fixture
def window(qtbot, tmp_config_dir):
    from Frontend.GUI import MainWindow

    win = MainWindow()
    qtbot.addWidget(win)
    return win


class TestTrayIcon:
    def test_the_tray_icon_is_always_set(self, window):
        """An icon without an image stays invisible in the tray."""
        assert not window.tray_icon.icon().isNull()


class TestModelSettings:
    def test_the_model_field_shows_the_provider_default(self, window):
        assert window.llm_model_input.text() == LLM_DEFAULT_MODELS["groq"]

    def test_a_model_changed_on_disk_is_adopted(self, window):
        """A model replaced at runtime must not be overwritten by a save."""
        config = load_config()
        config["llm_model"] = "replacement/model"
        save_config(config)

        window.save()

        assert load_config()["llm_model"] == "replacement/model"
        assert window.llm_model_input.text() == "replacement/model"

    def test_a_hand_written_model_is_kept(self, window):
        config = load_config()
        config["llm_model"] = "replacement/model"
        save_config(config)

        window.llm_model_input.setText("my-own/model")
        window.save()

        assert load_config()["llm_model"] == "my-own/model"

    def test_changing_the_provider_resets_a_runtime_model(self, window):
        """A model that belongs to the old provider is dropped."""
        from Backend import digest_generator

        digest_generator._switch_model("groq/some-model")
        window.llm_model_input.setText("groq/some-model")
        window.llm_provider_input.setText("openai")

        window.save()

        assert load_config()["llm_model"] == LLM_DEFAULT_MODELS["openai"]


class TestLayout:
    """The sidebar used to squeeze its content instead of scrolling."""

    def _sidebar_area(self, window) -> QScrollArea:
        area = window.findChild(QScrollArea, "sidebar_scroll")
        assert area is not None
        return area

    def test_the_tagline_does_not_overlap_the_accent(self, window):
        tagline = window.findChild(QLabel, "tagline")
        accent = window.findChild(QLabel, "tagline_accent")
        assert tagline is not None and accent is not None

        assert tagline.geometry().bottom() <= accent.geometry().top()

    def test_the_sidebar_scrolls_instead_of_clipping(self, window):
        area = self._sidebar_area(window)
        assert area.widgetResizable() is True
        assert area.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff

    def test_the_save_button_is_fully_visible(self, window):
        """SAVE CONFIG was clipped off the bottom of the sidebar."""
        window.resize(1360, 768)
        window.show()
        QApplication.processEvents()

        area = self._sidebar_area(window)
        sidebar = area.widget()
        save_btn = next(
            b for b in sidebar.findChildren(QPushButton) if b.text() == "SAVE CONFIG"
        )

        top = save_btn.mapTo(area.viewport(), QPoint(0, 0)).y()
        assert top >= 0
        assert top + save_btn.height() <= area.viewport().height()

    def test_the_repo_list_does_not_scroll_horizontally(self, window):
        assert window.repo_list.horizontalScrollBarPolicy() == (
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        assert window.repo_list.textElideMode() == Qt.TextElideMode.ElideRight

    def test_long_repo_descriptions_are_elided(self, window):
        """A long description must not widen the list."""
        window.on_fetched([{
            "name": "repo",
            "description": "x" * 500,
            "html_url": "https://github.com/o/repo",
            "owner": {"login": "o"},
        }])
        QApplication.processEvents()

        assert window.repo_list.horizontalScrollBar().maximum() == 0
        assert window.repo_list.horizontalScrollBar().isVisible() is False
