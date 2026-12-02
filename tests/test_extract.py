import sqlite3

import polars as pl

from usda_gnatsgo import catalog, config, extract


def _release(tmp_path) -> catalog.Release:
    gpkg = tmp_path / "gNATSGO_02_13_2026.gpkg"
    with sqlite3.connect(gpkg) as conn:
        conn.execute("CREATE TABLE muaggatt (mukey TEXT, hydgrpdcd TEXT, drclassdcd TEXT)")
        conn.execute("INSERT INTO muaggatt VALUES ('100', 'A', 'Well drained'), ('200', NULL, NULL)")
    return catalog.Release(
        directory=tmp_path,
        geopackage=gpkg,
        archive=None,
        release_date=config.RELEASE_DATE,
        release_date_source="test fixture",
    )


def test_extract_is_current_only_for_the_same_columns_and_filter(tmp_path):
    release = _release(tmp_path)
    old = extract.TableSpec("muaggatt", ("mukey", "hydgrpdcd"))
    out = tmp_path / "muaggatt.parquet"
    extract.extract_table(release, old, out)

    assert extract.is_current(release, old, out)
    # a column added to REQUIRED_COLUMNS must trigger a re-extract
    assert not extract.is_current(release, extract.TableSpec("muaggatt", (*old.columns, "drclassdcd")), out)
    assert not extract.is_current(release, extract.TableSpec("muaggatt", old.columns, where="mukey = '100'"), out)


def test_extract_all_re_extracts_when_columns_change(tmp_path, monkeypatch):
    release = _release(tmp_path)
    monkeypatch.setattr(extract, "TABLES", {"muaggatt": extract.TableSpec("muaggatt", ("mukey", "hydgrpdcd"))})
    out_dir = extract.extract_all(release, tmp_path / "work")

    monkeypatch.setattr(
        extract, "TABLES", {"muaggatt": extract.TableSpec("muaggatt", ("mukey", "hydgrpdcd", "drclassdcd"))}
    )
    extract.extract_all(release, tmp_path / "work")
    frame = pl.read_parquet(out_dir / "muaggatt.parquet")
    assert frame.columns == ["mukey", "hydgrpdcd", "drclassdcd"]
    assert frame["mukey"].to_list() == [100, 200]
