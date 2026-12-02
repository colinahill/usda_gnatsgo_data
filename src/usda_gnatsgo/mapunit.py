"""Map-unit-level derivations: terrain (dominant component), surface texture,
hydrologic soil group percents, and muaggatt class codes."""

from __future__ import annotations

import polars as pl

from . import aggregate, config

TERRAIN_COLUMNS = {
    "slope": "slope_r",
    "slope_length": "slopelenusle_r",
    "elevation": "elev_r",
    "aspect": "aspectrep",
}


def terrain(components: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Dominant-component representative terrain values.

    Returns (values frame: mukey + 4 terrain columns, audit frame recording the
    selected cokey / comppct_r / majcompflag per mukey).
    """
    dominant = aggregate.dominant_component(components)
    values = dominant.join(components.select("cokey", *TERRAIN_COLUMNS.values()), on="cokey", how="left").select(
        "mukey", *[pl.col(src).alias(name) for name, src in TERRAIN_COLUMNS.items()]
    )
    audit = dominant.select(
        "mukey",
        pl.col("cokey").alias("selected_cokey"),
        pl.col("comppct_r").alias("selected_comppct_r"),
        pl.col("majcompflag").alias("selected_majcompflag"),
    )
    return values.sort("mukey"), audit.sort("mukey")


def surface_texture(components: pl.DataFrame, horizons: pl.DataFrame, chtexturegrp: pl.DataFrame) -> pl.DataFrame:
    """Surface texture group string of the dominant component (SDV 'Surface
    Texture' semantics): the dominant component's surface horizon (lowest
    hzdept_r, ties by ascending chkey), RV chtexturegrp row (rvindicator =
    'Yes', ties by ascending chtgkey).

    Returns mukey, texture, texdesc (strings; dictionary encoding happens at
    intermediate-build time so codes cover the whole release).
    """
    dominant = aggregate.dominant_component(components).select("mukey", "cokey")

    surface_horizon = (
        horizons.filter(pl.col("hzdept_r").is_not_null() & pl.col("hzdepb_r").is_not_null())
        .sort(["hzdept_r", "chkey"])
        .group_by("cokey", maintain_order=True)
        .agg(pl.col("chkey").first())
    )

    rv_texture = (
        chtexturegrp.filter((pl.col("rvindicator").fill_null("") == "Yes") & pl.col("texture").is_not_null())
        .sort("chtgkey")
        .group_by("chkey", maintain_order=True)
        .agg(pl.col("texture").first(), pl.col("texdesc").first())
    )

    return (
        dominant.join(surface_horizon, on="cokey", how="left")
        .join(rv_texture, on="chkey", how="left")
        .select("mukey", "texture", "texdesc")
        .sort("mukey")
    )


def _require_domain(series: pl.Series, allowed: tuple[str, ...], label: str) -> None:
    unknown = sorted(set(series.drop_nulls().unique()) - set(allowed))
    if unknown:
        raise ValueError(f"{label}: values outside the expected domain {list(allowed)}: {unknown}")


def hydrologic_group_percent(components: pl.DataFrame) -> pl.DataFrame:
    """Summed comppct_r per hydrologic soil group, one hsg_pct_* column each.

    Raw sums, not normalized. A component counts only when it has both a hydgrp
    and a comppct_r; a map unit with none is left out, so its pixels keep the
    fill value.
    """
    _require_domain(components["hydgrp"], config.HYDROLOGIC_GROUPS, "component.hydgrp")
    return (
        components.filter(pl.col("hydgrp").is_not_null() & pl.col("comppct_r").is_not_null())
        .group_by("mukey")
        .agg(
            pl.col("comppct_r").filter(pl.col("hydgrp").eq(group)).sum().alias(config.hsg_column(group))
            for group in config.HYDROLOGIC_GROUPS
        )
        .sort("mukey")
    )


def muaggatt_classes(muaggatt: pl.DataFrame) -> pl.DataFrame:
    """The muaggatt dominant-condition columns as their fixed integer codes
    (VariableSpec.class_names); nulls stay null."""
    specs = [v for v in config.VARIABLES if v.algorithm_id == "muaggatt_dominant_condition"]
    for spec in specs:
        field = spec.source_fields[0]
        _require_domain(muaggatt[field], tuple(spec.class_names.values()), f"muaggatt.{field}")
    return muaggatt.select(
        "mukey",
        *[
            pl.col(spec.source_fields[0])
            .replace_strict({name: code for code, name in spec.class_names.items()}, return_dtype=pl.UInt8)
            .alias(spec.name)
            for spec in specs
        ],
    ).sort("mukey")
