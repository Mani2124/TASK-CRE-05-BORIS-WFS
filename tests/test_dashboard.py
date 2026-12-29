from pathlib import Path
from streamlit.testing.v1 import AppTest
from src.config import Source
from src.pipeline import Result
from tests.test_pipeline import records

APP = str(Path(__file__).parents[1] / "app.py")


def test_dashboard_starts_and_nrw_switch_has_no_stale_write():
    app = AppTest.from_file(APP).run()
    assert not app.exception
    app.selectbox[0].select("NRW · assigned endpoint").run()
    assert not app.exception
    assert any("wfs_nw_boris" in item.value for item in app.text_input)
    store = next(
        b for b in app.button if b.label == "Store validated results in PostGIS"
    )
    assert store.disabled


def test_review_and_exports_without_database():
    app = AppTest.from_file(APP)
    report = {
        "fetched": 3,
        "accepted": 3,
        "repaired": 0,
        "rejected": [],
        "complete_for_query": False,
        "number_matched": 8201,
        "coverage_note": "Captured live fixture; partial sample",
        "started_at": "fixture-test",
    }
    app.session_state["result"] = {
        "signature": Source().signature,
        "value": Result(records(), report),
    }
    app.run()
    assert not app.exception
    button = next(b for b in app.button if b.label == "Prepare export files")
    button.click().run()
    assert not app.exception
    exports = app.session_state["exports"]
    assert exports["gpkg"].startswith(b"SQLite format 3")
