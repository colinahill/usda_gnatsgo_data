import polars as pl
import pytest

from usda_gnatsgo import mapunit, metadata

from .conftest import chtexturegrp_frame, components_frame, horizons_frame


def test_terrain_uses_dominant_component():
    values, audit = mapunit.terrain(components_frame())
    row = values.filter(pl.col("mukey") == 100).to_dicts()[0]
    assert row["slope"] == pytest.approx(5.0)  # c1 (60%) wins over c2 (40%)
    assert row["aspect"] == pytest.approx(180.0)
    audit_row = audit.filter(pl.col("mukey") == 100).to_dicts()[0]
    assert audit_row["selected_cokey"] == "c1"
    assert audit_row["selected_comppct_r"] == pytest.approx(60.0)


def test_terrain_missing_values_stay_null():
    values, _ = mapunit.terrain(components_frame())
    row = values.filter(pl.col("mukey") == 200).to_dicts()[0]
    assert row["slope"] is None and row["elevation"] is None


def test_hydrologic_group_percent_sums_component_percent_per_group():
    components = pl.DataFrame(
        {
            "mukey": [1, 1, 1, 1, 2, 2, 3],
            "cokey": ["a", "b", "c", "d", "e", "f", "g"],
            "comppct_r": [50.0, 20.0, 20.0, 10.0, 70.0, 30.0, None],
            "hydgrp": ["A", "A", "B/D", None, None, None, "C"],
        }
    )
    shares = mapunit.hydrologic_group_percent(components)
    # unrated component d is not counted; map unit 2 has no rated component, and
    # map unit 3's only rated component has no percent, so both stay missing
    assert shares["mukey"].to_list() == [1]
    row = shares.to_dicts()[0]
    assert (row["hsg_pct_a"], row["hsg_pct_bd"]) == (70.0, 20.0)
    assert row["hsg_pct_b"] == row["hsg_pct_cd"] == 0.0


def test_hydrologic_group_percent_rejects_unknown_groups():
    components = pl.DataFrame({"mukey": [1], "cokey": ["a"], "comppct_r": [100.0], "hydgrp": ["E"]})
    with pytest.raises(ValueError, match=r"component\.hydgrp.*\['E'\]"):
        mapunit.hydrologic_group_percent(components)


def test_muaggatt_classes_use_the_fixed_codes():
    muaggatt = pl.DataFrame(
        {
            "mukey": [2, 1, 3],
            "hydgrpdcd": ["C/D", "A", None],
            "drclassdcd": ["Subaqueous", "Excessively drained", None],
        }
    )
    coded = mapunit.muaggatt_classes(muaggatt)
    assert coded.to_dicts() == [
        {"mukey": 1, "hydgrpdcd": 1, "drclassdcd": 1},
        {"mukey": 2, "hydgrpdcd": 7, "drclassdcd": 8},
        {"mukey": 3, "hydgrpdcd": None, "drclassdcd": None},
    ]
    assert coded.schema["hydgrpdcd"] == pl.UInt8


def test_muaggatt_classes_reject_unknown_values():
    muaggatt = pl.DataFrame({"mukey": [1], "hydgrpdcd": ["B"], "drclassdcd": ["Drained"]})
    with pytest.raises(ValueError, match=r"muaggatt\.drclassdcd.*\['Drained'\]"):
        mapunit.muaggatt_classes(muaggatt)


def test_surface_texture_dominant_component_surface_horizon():
    texture = mapunit.surface_texture(components_frame(), horizons_frame(), chtexturegrp_frame())
    by_mukey = {row["mukey"]: row["texture"] for row in texture.to_dicts()}
    assert by_mukey[100] == "L"  # c1's surface horizon h1, not h2 (deeper) or c2
    assert by_mukey[300] == "STV-L"
    assert by_mukey[200] is None  # water component has no horizons


def test_surface_texture_rv_only():
    grp = chtexturegrp_frame().with_columns(
        pl.when(pl.col("chkey") == "h1").then(pl.lit("No")).otherwise(pl.col("rvindicator")).alias("rvindicator")
    )
    texture = mapunit.surface_texture(components_frame(), horizons_frame(), grp)
    assert texture.filter(pl.col("mukey") == 100)["texture"][0] is None


def test_texture_class_table_and_attrs():
    classes = metadata.texture_class_table([("SL", "Sandy loam"), ("L", "Loam"), ("SL", "dup ignored")])
    assert classes == {0: {"name": "L", "description": "Loam"}, 1: {"name": "SL", "description": "Sandy loam"}}
    attrs = metadata.texture_class_attrs(classes)
    assert attrs["flag_values"] == [0, 1]
    assert attrs["class_names"] == {"0": "L", "1": "SL"}
    assert attrs["flag_meanings"] == "l sl"
