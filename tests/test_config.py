"""Config validation and sweep expansion tests. No xarray, no dscim."""

import pytest

from dscim_cil.config import (
    DEFAULT_RUN,
    ConfigError,
    apply_overrides,
    apply_selectors,
    effective_settings,
    expand_sweep,
    normalize_config,
    output_path,
    plan_steps,
    produced_products,
    render_summary,
    resolved_config,
    run_inputs,
    run_outputs,
    save_path_for,
    validate_config,
)


def ssp_config() -> dict:
    return normalize_config(
        {
            "mode": "ssp",
            "climate": {
                "gases": ["CO2_Fossil"],
                "gmst_path": "/c/gmst.csv",
                "gmsl_path": "/c/gmsl.zarr",
                "gmst_fair_path": "/c/fair.nc",
                "gmsl_fair_path": "/c/fair_gmsl.zarr",
                "damages_pulse_conversion_path": "/c/conversion.nc4",
                "emission_scenarios": ["ssp245", "ssp370"],
            },
            "econ": {"path": "/e/econ.zarr"},
            "paths": {
                "reduced_damages_library": "/r/reduced",
                "results": "/r/results",
            },
            "sectors": {
                "coastal_v0.20": {
                    "sector_path": "/d/coastal.zarr",
                    "histclim": "histclim",
                    "delta": "delta",
                    "formula": "damages ~ -1 + gmsl + np.power(gmsl, 2)",
                },
                "AMEL_m0": {
                    "sector_path": "/d/amel.zarr",
                    "histclim": "summed_histclim",
                    "delta": "summed_delta",
                    "formula": "damages ~ -1 + anomaly + np.power(anomaly, 2)",
                },
            },
            "menu": {"fit_type": "ols"},
            "sweep": {
                "sectors": ["AMEL_m0", "coastal_v0.20"],
                "pulse_years": [2020],
                "menu_pairs": [
                    {"recipe": "adding_up", "discounting": "euler_ramsey"},
                    {"recipe": "risk_aversion", "discounting": "euler_ramsey"},
                ],
                "eta_rho": [[2.0, 0.0001]],
                "masks": [None],
                "fair_dims": [["simulation"]],
            },
            "reduce": {"reductions": ["cc", "no_cc"], "recipes": ["adding_up"]},
        }
    )


def rff_config() -> dict:
    return normalize_config(
        {
            "mode": "rff",
            "climate": {
                "gases": ["CO2_Fossil"],
                "gmst_path": "",
                "gmsl_path": "",
                "gmst_fair_path": "/i/gmst_pulse.nc4",
                "gmsl_fair_path": "/i/gmsl_pulse.nc4",
                "damages_pulse_conversion_path": "/i/conversion.nc4",
                "emission_scenarios": None,
            },
            "econ": {"path": "/i/rff_global_socioeconomics.nc4"},
            "paths": {"results": "/r/rff"},
            "sectors": {
                "CAMEL_m1_c0.20": {
                    "formula": (
                        "damages ~ -1 + anomaly + np.power(anomaly, 2) + gmsl + "
                        "np.power(gmsl, 2)"
                    ),
                    "damage_function_path": "/i/dfs/CAMEL_m1_c0.20",
                }
            },
            "menu": {
                "fair_aggregation": [],
                "save_files": ["uncollapsed_sccs"],
            },
            "sweep": {
                "sectors": ["CAMEL_m1_c0.20"],
                "pulse_years": [2020, 2030],
                "menu_pairs": [
                    {"recipe": "risk_aversion", "discounting": "euler_ramsey"}
                ],
                "eta_rho": [[1.421158116, 0.00461878399]],
            },
        }
    )


def errors_of(config: dict, **kwargs) -> str:
    with pytest.raises(ConfigError) as excinfo:
        validate_config(config, **kwargs)
    return "\n".join(excinfo.value.errors)


def test_valid_configs_pass():
    assert validate_config(ssp_config()) == []
    assert validate_config(rff_config()) == []


def test_override_precedence_yaml_then_conf():
    config = apply_overrides(ssp_config(), overrides=["sweep.pulse_years=[2030]"])
    assert config["sweep"]["pulse_years"] == [2030]
    assert ssp_config()["sweep"]["pulse_years"] == [2020]


def test_override_parses_yaml_scalars():
    config = apply_overrides(
        ssp_config(),
        overrides=["climate.ecs_mask_path=null", "runs..clip_gmsl=true"],
    )
    assert config["climate"]["ecs_mask_path"] is None
    assert config["runs"][DEFAULT_RUN]["clip_gmsl"] is True


def test_menu_normalizes_to_the_unnamed_run_after_overrides():
    raw = {"mode": "ssp", "menu": {"fit_type": "ols"}}
    sources = {"menu.clip_gmsl": "override", "sweep.sectors": "flag"}
    config = normalize_config(
        apply_overrides(raw, overrides=["menu.clip_gmsl=true"]), sources=sources
    )
    assert "menu" not in config
    assert config["runs"] == {DEFAULT_RUN: {"fit_type": "ols", "clip_gmsl": True}}
    assert sources == {
        f"runs.{DEFAULT_RUN}.clip_gmsl": "override",
        "sweep.sectors": "flag",
    }
    assert normalize_config({"mode": "ssp"})["runs"] == {DEFAULT_RUN: {}}


def test_menu_and_runs_together_is_an_error():
    with pytest.raises(ConfigError, match="not both"):
        normalize_config({"menu": {}, "runs": {"a": {}}})


def test_override_requires_key_value_shape():
    with pytest.raises(ConfigError, match="KEY=VALUE"):
        apply_overrides(ssp_config(), overrides=["no-equals-sign"])


def test_mode_is_required_and_explicit():
    config = ssp_config()
    del config["mode"]
    assert "2300" in errors_of(config)


def test_unknown_top_level_key_suggests():
    config = ssp_config()
    config["sweeps"] = config.pop("sweep")
    assert "did you mean 'sweep'" in errors_of(config)


def test_malformed_formula_names_whitelist_and_suggests():
    config = ssp_config()
    config["sectors"]["AMEL_m0"]["formula"] = (
        "damages ~ -1 anomaly + np.power(anomaly, 2)"  # real case: missing '+'
    )
    message = errors_of(config)
    assert "12 formulas" in message
    assert "did you mean" in message


def test_constant_gwr_blocked_with_reason_and_citation():
    config = ssp_config()
    config["sweep"]["menu_pairs"] = [
        {"recipe": "adding_up", "discounting": "constant_gwr"}
    ]
    message = errors_of(config)
    assert "UnboundLocalError" in message
    assert "--allow-unsupported" in message


def test_allow_unsupported_downgrades_to_warning():
    config = ssp_config()
    config["sweep"]["menu_pairs"] = [
        {"recipe": "adding_up", "discounting": "constant_gwr"}
    ]
    warnings = validate_config(config, allow_unsupported=True)
    assert any("constant_gwr" in w for w in warnings)


def test_quantreg_blocked_but_allowed_with_flag():
    config = ssp_config()
    config["runs"][DEFAULT_RUN]["fit_type"] = "quantreg"
    assert "risk_aversion" in errors_of(config)
    assert validate_config(config, allow_unsupported=True)


def test_uncollapsed_is_not_a_fair_aggregation_member():
    config = ssp_config()
    config["runs"][DEFAULT_RUN]["fair_aggregation"] = ["uncollapsed"]
    message = errors_of(config)
    assert "scc" in message
    assert "NotImplementedError" in message


def test_median_params_requires_simulation_fair_dims():
    config = ssp_config()
    config["runs"][DEFAULT_RUN]["fair_aggregation"] = ["median_params"]
    config["sweep"]["fair_dims"] = [["simulation"], ["simulation", "rcp"]]
    assert "median_params" in errors_of(config)


def test_clip_gmsl_requires_gmsl_quadratic_formula():
    config = ssp_config()
    config["runs"][DEFAULT_RUN]["clip_gmsl"] = True
    assert "clip_gmsl" in errors_of(config)  # AMEL_m0 formula is anomaly-only


def test_weitzman_parameter_accepts_zero():
    config = ssp_config()
    config["runs"][DEFAULT_RUN]["weitzman_parameter"] = [0, 0.1]
    assert validate_config(config) == []


def test_weitzman_parameter_rejects_negative():
    config = ssp_config()
    config["runs"][DEFAULT_RUN]["weitzman_parameter"] = [-0.1]
    assert "non-negative" in errors_of(config)


def test_equity_cannot_be_reduced():
    config = ssp_config()
    config["reduce"]["recipes"] = ["equity"]
    assert "risk_aversion" in errors_of(config)


def test_rff_requires_null_emission_scenarios():
    config = rff_config()
    config["climate"]["emission_scenarios"] = ["ssp245"]
    assert "emission_scenarios" in errors_of(config)


def test_rff_requires_coefficients_per_sector():
    config = rff_config()
    del config["sectors"]["CAMEL_m1_c0.20"]["damage_function_path"]
    message = errors_of(config)
    assert "damage_function_path" in message
    assert "ce_path" in message


def test_rff_rejects_mask_and_fair_dims_axes():
    config = rff_config()
    config["sweep"]["masks"] = [None]
    assert "rff" in errors_of(config)


def test_rff_rejects_reduce_block():
    config = rff_config()
    config["reduce"] = {"reductions": ["cc"], "recipes": ["adding_up"]}
    assert "reduce" in errors_of(config)


def regional_config() -> dict:
    config = rff_config()
    config["mode"] = "ssp"
    config["climate"]["gmst_path"] = "/c/gmst.csv"
    config["climate"]["emission_scenarios"] = ["ssp245", "ssp370"]
    config["runs"][DEFAULT_RUN].update(
        {"geography": "ir", "individual_region": "USA.14.608"}
    )
    return config


def two_run_config() -> dict:
    """The regional reproduction's shape: ir damages, globe discounting."""
    config = regional_config()
    settings = config["runs"].pop(DEFAULT_RUN)
    globe = {
        k: v for k, v in settings.items() if k not in ("geography", "individual_region")
    }
    config["runs"] = {
        "damages": {
            **settings,
            "save_files": ["uncollapsed_marginal_damages"],
            "sectors": {"CAMEL_m1_c0.20": {"damage_function_path": "/i/ir_dfs"}},
        },
        "discounting": {**globe, "save_files": ["uncollapsed_discount_factors"]},
    }
    config["scc"] = {
        "output": "/o/scc",
        "marginal_damages_from": "damages",
        "discount_factors_from": "discounting",
        "discount_factors_sel": {"ssp": ["SSP2"], "model": "IIASA GDP"},
    }
    return config


def test_two_run_config_is_valid():
    assert validate_config(two_run_config()) == []


def test_named_runs_are_path_segments_and_so_is_the_region():
    config = two_run_config()
    runs = expand_sweep(config)
    assert [r.name for r in runs] == [
        "damages",
        "damages",
        "discounting",
        "discounting",
    ]
    assert save_path_for(config, runs[0]) == (
        "/r/rff/damages/CAMEL_m1_c0.20/2020/unmasked/USA.14.608"
    )
    assert save_path_for(config, runs[2]) == (
        "/r/rff/discounting/CAMEL_m1_c0.20/2020/unmasked"
    )
    outputs = [p for run in runs for p in run_outputs(config, run)]
    assert len(set(outputs)) == len(outputs) == 4


def test_menu_run_adds_no_path_segment():
    config = rff_config()
    (run, _) = expand_sweep(config)
    assert run.name == DEFAULT_RUN
    assert save_path_for(config, run) == "/r/rff/CAMEL_m1_c0.20/2020/unmasked"


def test_run_sector_override_applies_to_that_run_only():
    config = two_run_config()
    runs = expand_sweep(config)
    coefficient = {
        r.name: next(i.path for i in run_inputs(config, r) if "coefficients" in i.kind)
        for r in runs
    }
    assert coefficient["damages"].startswith("/i/ir_dfs/")
    assert coefficient["discounting"].startswith("/i/dfs/CAMEL_m1_c0.20/")


def test_run_sector_override_is_narrow():
    config = two_run_config()
    config["runs"]["damages"]["sectors"]["CAMEL_m1_c0.20"]["formula"] = "x"
    config["runs"]["damages"]["sectors"]["nope"] = {"damage_function_path": "/x"}
    message = errors_of(config)
    assert "may set only ['damage_function_path']" in message
    assert "'nope' names no sector" in message


def test_run_names_must_be_path_segments():
    config = two_run_config()
    config["runs"]["a/b"] = config["runs"]["discounting"]
    assert "usable as a directory name" in errors_of(config)


def test_unnamed_run_cannot_sit_beside_named_runs():
    config = two_run_config()
    config["runs"][DEFAULT_RUN] = {}
    assert "cannot sit beside named runs" in errors_of(config)


def test_run_messages_name_only_the_runs_that_raise():
    config = two_run_config()
    config["runs"]["damages"]["fit_type"] = "lasso"
    assert "run 'damages': fit_type 'lasso'" in errors_of(config)
    config["runs"]["discounting"]["fit_type"] = "lasso"
    message = errors_of(config)
    assert "fit_type 'lasso'" in message
    assert "run 'damages'" not in message


def test_scc_names_runs_and_checks_each_runs_save_files():
    config = two_run_config()
    del config["scc"]["marginal_damages_from"]
    assert "scc.marginal_damages_from is required" in errors_of(config)

    config = two_run_config()
    config["scc"]["discount_factors_from"] = "nope"
    assert "scc.discount_factors_from must name a run" in errors_of(config)

    config = two_run_config()
    config["runs"]["damages"]["save_files"] = ["uncollapsed_discount_factors"]
    message = errors_of(config)
    assert "from run 'damages'" in message
    assert "uncollapsed_marginal_damages" in message

    config = two_run_config()
    config["scc"]["discount_factors_sel"] = ["SSP2"]
    assert "discount_factors_sel must map" in errors_of(config)


def test_scc_plan_declares_the_composed_files():
    config = two_run_config()
    step = next(s for s in plan_steps(config) if s.name == "scc")
    assert [i.kind for i in step.inputs][:2] == [
        "uncollapsed marginal damages",
        "uncollapsed discount factors",
    ]
    assert "/r/rff/damages/" in step.inputs[0].path
    assert "/r/rff/discounting/" in step.inputs[1].path
    stem = "risk_aversion_euler_ramsey_eta1.421158116_rho0.00461878399_scghg.nc4"
    assert step.outputs == tuple(
        f"/o/scc/CAMEL_m1_c0.20/{year}/unmasked/USA.14.608/{stem}"
        for year in (2020, 2030)
    )


def test_settings_that_differ_per_run_show_each_run():
    rows = {
        name: (value, origin)
        for name, value, origin in effective_settings(
            two_run_config(), sources={"runs.damages.individual_region": "override"}
        )
    }
    assert rows["geography"] == (
        {"damages": "ir", "discounting": None},
        "config, default",
    )
    assert rows["individual_region"][1] == "override, default"
    assert rows["fair_aggregation"] == ([], "config")


def test_combine_needs_a_menu_block():
    config = two_run_config()
    config["combine"] = {"target": "CAMEL_m1_c0.20", "coastal": "x", "amel": "y"}
    assert "combine needs a config with a menu block" in errors_of(config)


def test_regional_keys_are_accepted():
    assert validate_config(regional_config()) == []
    config = regional_config()
    config["runs"][DEFAULT_RUN].update(
        {"geography": "country", "country_mapping_path": "/m/matched_CIL_ISO.csv"}
    )
    del config["runs"][DEFAULT_RUN]["individual_region"]
    assert validate_config(config) == []
    config["runs"][DEFAULT_RUN]["country_ISOs"] = config["runs"][DEFAULT_RUN].pop(
        "country_mapping_path"
    )
    assert validate_config(config) == []


def test_geography_must_be_canonical():
    config = regional_config()
    config["runs"][DEFAULT_RUN]["geography"] = "global"
    assert "'globe'" in errors_of(config)


def test_individual_region_needs_ir():
    config = regional_config()
    config["runs"][DEFAULT_RUN]["geography"] = "globe"
    assert "needs geography 'ir'" in errors_of(config)


def test_country_geography_needs_mapping():
    config = regional_config()
    config["runs"][DEFAULT_RUN]["geography"] = "country"
    del config["runs"][DEFAULT_RUN]["individual_region"]
    assert "country_mapping_path" in errors_of(config)


def test_regional_geography_cannot_fit():
    config = ssp_config()
    config["runs"][DEFAULT_RUN]["geography"] = "ir"
    assert "damage_function_calculation" in errors_of(config)


def test_regional_keys_are_menu_keys_not_climate_keys():
    config = regional_config()
    config["climate"]["geography"] = config["runs"][DEFAULT_RUN].pop("geography")
    assert "unknown climate key 'geography'" in errors_of(config)


def test_sweep_expansion_count_and_axes():
    config = ssp_config()
    config["sweep"]["masks"] = [None, "truncate_at_ecs995symmetric_passing_mask"]
    runs = expand_sweep(config)
    # 2 sectors x 1 pulse year x 2 pairs x 1 eta_rho x 2 masks x 1 fair_dims
    assert len(runs) == 8
    masks = {run.mask for run in runs}
    assert masks == {None, "truncate_at_ecs995symmetric_passing_mask"}


def test_masked_sweep_is_unsupported_but_overridable():
    config = ssp_config()
    config["sweep"]["masks"] = [None, "truncate_at_ecs995symmetric_passing_mask"]
    message = errors_of(config)
    assert "Dataset.update" in message
    warnings = validate_config(config, allow_unsupported=True)
    assert any("mask" in w for w in warnings)


def test_rff_expansion_has_no_mask_axis():
    runs = expand_sweep(rff_config())
    assert len(runs) == 2  # 2 pulse years
    assert all(run.mask is None for run in runs)


def test_save_path_mask_and_fair_dims_layout():
    config = ssp_config()
    config["sweep"]["masks"] = [None, "truncate_at_ecs995symmetric_passing_mask"]
    config["sweep"]["fair_dims"] = [["simulation", "rcp"]]
    runs = expand_sweep(config)
    masked = next(run for run in runs if run.mask)
    path = save_path_for(config, masked)
    assert path.endswith("truncate_at_ecs995symmetric_passing_mask/fair_collapsed_rcp")
    assert "/AMEL_m0/2020/" in path or "/coastal_v0.20/2020/" in path


def test_reduced_input_naming_matches_dscim_main():
    config = ssp_config()
    runs = expand_sweep(config)
    adding_up = next(run for run in runs if run.recipe == "adding_up")
    risky = next(run for run in runs if run.recipe == "risk_aversion")
    adding_inputs = "\n".join(i.path for i in run_inputs(config, adding_up))
    risky_inputs = "\n".join(i.path for i in run_inputs(config, risky))
    assert "adding_up_cc.zarr" in adding_inputs  # unsuffixed on main
    assert "risk_aversion_cc_eta2.0.zarr" in risky_inputs


def test_reduced_inputs_name_their_producer():
    config = ssp_config()
    run = expand_sweep(config)[0]
    producers = {i.path: i.producer for i in run_inputs(config, run)}
    reduced = [p for p in producers if p.endswith(".zarr") and "reduced" in p]
    assert reduced
    assert all(producers[p] == "reduce" for p in reduced)
    climate = [p for p in producers if "fair" in p or "gmst" in p]
    assert all(producers[p] == "" for p in climate)


def test_gmsl_inputs_only_for_gmsl_sectors():
    config = ssp_config()
    runs = expand_sweep(config)
    amel = next(r for r in runs if r.sector == "AMEL_m0")
    coastal = next(r for r in runs if r.sector == "coastal_v0.20")
    amel_paths = "\n".join(i.path for i in run_inputs(config, amel))
    coastal_paths = "\n".join(i.path for i in run_inputs(config, coastal))
    assert "gmsl" not in amel_paths  # anomaly-only formula
    assert "fair_gmsl.zarr" in coastal_paths
    assert "/c/gmsl.zarr" in coastal_paths


def test_rff_inputs_include_coefficient_file_marked_external():
    config = rff_config()
    run = expand_sweep(config)[0]
    inputs = run_inputs(config, run)
    coefficient = next(i for i in inputs if "damage_function_coefficients" in i.path)
    assert (
        "risk_aversion_euler_ramsey_eta1.421158116_rho0.00461878399"
        "_damage_function_coefficients.nc4" in coefficient.path
    )
    assert coefficient.producer == ""  # precomputed, external in rff


def test_outputs_follow_save_decorator_naming():
    config = rff_config()
    run = expand_sweep(config)[0]
    outputs = run_outputs(config, run)
    assert len(outputs) == 1
    assert outputs[0].endswith(
        "risk_aversion_euler_ramsey_eta1.421158116_rho0.00461878399"
        "_uncollapsed_sccs.nc4"
    )


def test_points_artifact_is_csv():
    config = ssp_config()
    config["runs"][DEFAULT_RUN]["save_files"] = ["damage_function_points", "scc"]
    run = expand_sweep(config)[0]
    extensions = {path.rsplit(".", 1)[1] for path in run_outputs(config, run)}
    assert extensions == {"csv", "nc4"}


def test_points_artifact_is_netcdf_under_regional_geography():
    config = ssp_config()
    config["runs"][DEFAULT_RUN]["geography"] = "country"
    run = expand_sweep(config)[0]
    assert output_path(config, run, "damage_function_points").endswith(
        "_damage_function_points.nc4"
    )


def test_output_path_carries_filename_suffix():
    config = ssp_config()
    config["runs"][DEFAULT_RUN]["filename_suffix"] = "_v2"
    run = expand_sweep(config)[0]
    assert output_path(config, run, "scc").endswith("_scc_v2.nc4")


def test_constant_discounting_produces_no_discount_factors():
    config = ssp_config()
    config["sweep"]["menu_pairs"] = [{"recipe": "adding_up", "discounting": "constant"}]
    run = expand_sweep(config)[0]
    products = produced_products(config, run)
    assert "discount_factors" not in products
    assert "uncollapsed_discount_factors" in products
    assert "scc" in products


def test_quantreg_produces_iqr_and_no_uncollapsed_streams():
    config = ssp_config()
    config["runs"][DEFAULT_RUN]["fit_type"] = "quantreg"
    config["runs"][DEFAULT_RUN]["save_files"] = [
        "uncollapsed_marginal_damages",
        "uncollapsed_discount_factors",
        "uncollapsed_sccs",
        "full_uncertainty_iqr",
        "stat_uncertainty_iqr",
    ]
    run = expand_sweep(config)[0]
    assert produced_products(config, run) == [
        "uncollapsed_sccs",
        "full_uncertainty_iqr",
        "stat_uncertainty_iqr",
    ]
    config["runs"][DEFAULT_RUN]["fair_aggregation"] = []
    assert produced_products(config, run) == [
        "uncollapsed_sccs",
        "full_uncertainty_iqr",
    ]


def test_empty_fair_aggregation_produces_no_collapsed_outputs():
    config = ssp_config()
    config["runs"][DEFAULT_RUN]["fair_aggregation"] = []
    run = expand_sweep(config)[0]
    products = produced_products(config, run)
    for product in ("scc", "marginal_damages", "discount_factors"):
        assert product not in products
    assert "uncollapsed_marginal_damages" in products


def test_coefficient_runs_produce_no_points_and_fit_only_if_supplied(tmp_path):
    config = rff_config()
    config["sectors"]["CAMEL_m1_c0.20"]["damage_function_path"] = str(tmp_path)
    config["runs"][DEFAULT_RUN]["save_files"] = [
        "damage_function_points",
        "damage_function_coefficients",
        "damage_function_fit",
    ]
    run = expand_sweep(config)[0]
    assert produced_products(config, run) == ["damage_function_coefficients"]
    stem = f"{run.recipe}_{run.discounting}_eta{run.eta}_rho{run.rho}"
    (tmp_path / f"{stem}_damage_function_fit.nc4").touch()
    assert produced_products(config, run) == [
        "damage_function_coefficients",
        "damage_function_fit",
    ]


def test_selectors_filter_configured_sweep():
    config = apply_selectors(ssp_config(), sectors=("AMEL_m0",), recipes=("adding_up",))
    sweep = config["sweep"]
    assert sweep["sectors"] == ["AMEL_m0"]
    assert sweep["menu_pairs"] == [
        {"recipe": "adding_up", "discounting": "euler_ramsey"}
    ]


def test_selectors_outside_sweep_error():
    with pytest.raises(ConfigError, match="matches nothing"):
        apply_selectors(ssp_config(), sectors=("nonexistent",))


def test_selectors_define_missing_sweep_axes():
    config = ssp_config()
    del config["sweep"]
    config = apply_selectors(
        config,
        sectors=("AMEL_m0",),
        pulse_years=(2020,),
        recipes=("adding_up",),
        discountings=("euler_ramsey",),
        eta=2.0,
        rho=0.0001,
    )
    assert validate_config(config) == []
    assert len(expand_sweep(config)) == 1


def test_selectors_eta_requires_rho():
    with pytest.raises(ConfigError, match="together"):
        apply_selectors(ssp_config(), eta=2.0)


def test_selectors_mask_unmasked_maps_to_none():
    config = apply_selectors(ssp_config(), masks=("unmasked",))
    assert config["sweep"]["masks"] == [None]


def test_resolved_config_fills_only_non_scientific_defaults():
    resolved = resolved_config(ssp_config())
    menu = resolved["runs"][DEFAULT_RUN]
    assert menu["ext_method"] == "global_c_ratio"
    assert menu["weitzman_parameter"] == [0.1, 0.5]
    assert menu["discrete_discounting"] is False
    # scientific selections are never filled
    assert "eta" not in menu
    assert "rho" not in menu
    assert "discounting_type" not in menu
    assert resolved["climate"]["base_period"] == [2001, 2010]


def test_render_summary_groups_missing_by_producer():
    config = ssp_config()
    runs = expand_sweep(config)
    report = render_summary(config, runs)
    assert f"runs: {len(runs)}" in report
    assert "external: provide these files" in report
    assert "produced by `dscim-cil reduce CONFIG`" in report
    assert f"blocked runs: {len(runs)} of {len(runs)}" in report
    assert "--verbose" in report


def test_plan_steps_order_and_producers():
    config = ssp_config()
    config["aggregates"] = {"AMEL_m0": ["coastal_v0.20"]}
    config["sectors"]["CAMEL_x"] = {
        "formula": (
            "damages ~ -1 + anomaly + np.power(anomaly, 2) + gmsl + np.power(gmsl, 2)"
        ),
        "damage_function_path": "/r/results/CAMEL_x/2020/unmasked",
    }
    config["sweep"]["sectors"].append("CAMEL_x")
    config["combine"] = {
        "target": "CAMEL_x",
        "coastal": "coastal_v0.20",
        "amel": "AMEL_m0",
    }
    assert validate_config(config) == []
    steps = plan_steps(config)
    names = [s.name for s in steps]
    assert names == ["sum-sectors", "reduce", "run", "combine", "run"]
    combine_step = steps[3]
    assert all(i.producer == "run" for i in combine_step.inputs)
    coefficient_run = steps[4]
    target_inputs = [i for i in coefficient_run.inputs if "coefficients" in i.kind]
    assert all(i.producer == "combine" for i in target_inputs)
    assert all("blocked-by-" in s.status() for s in steps)


def test_combine_step_uses_swept_pulse_years_and_masks():
    config = ssp_config()
    config["sectors"]["CAMEL_x"] = {
        "formula": (
            "damages ~ -1 + anomaly + np.power(anomaly, 2) + gmsl + np.power(gmsl, 2)"
        ),
        "damage_function_path": "/r/results/CAMEL_x/2030/unmasked",
    }
    config["sweep"]["sectors"].append("CAMEL_x")
    config["sweep"]["pulse_years"] = [2030, 2040]
    config["sweep"]["masks"] = [None, "mask_a"]
    config["combine"] = {
        "target": "CAMEL_x",
        "coastal": "coastal_v0.20",
        "amel": "AMEL_m0",
    }
    combine_step = next(s for s in plan_steps(config) if s.name == "combine")
    results = config["paths"]["results"]
    stem = "adding_up_euler_ramsey_eta2.0_rho0.0001_damage_function_coefficients.nc4"
    for year in (2030, 2040):
        for mask in ("unmasked", "mask_a"):
            assert f"{results}/CAMEL_x/{year}/{mask}/{stem}" in combine_step.outputs
            for source in ("coastal_v0.20", "AMEL_m0"):
                path = f"{results}/{source}/{year}/{mask}/{stem}"
                assert path in [i.path for i in combine_step.inputs]
    assert not any("/2020/" in i.path for i in combine_step.inputs)
    assert not any("/2020/" in path for path in combine_step.outputs)


def test_combine_block_validation():
    config = ssp_config()
    config["combine"] = {
        "target": "AMEL_m0",
        "coastal": "coastal_v0.20",
        "amel": "AMEL_m0",
    }
    assert "coefficient-only" in errors_of(config)


def test_combine_rejected_in_rff():
    config = rff_config()
    config["combine"] = {
        "target": "CAMEL_m1_c0.20",
        "coastal": "CAMEL_m1_c0.20",
        "amel": "CAMEL_m1_c0.20",
    }
    assert "rff" in errors_of(config)


def test_settings_summary_separates_config_from_default():
    from dscim_cil.config import settings_summary

    report = settings_summary(ssp_config())
    assert "settings:" in report
    eta_line = next(
        line for line in report.splitlines() if line.strip().startswith("eta ")
    )
    assert "(config)" in eta_line
    fit_line = next(
        line for line in report.splitlines() if line.strip().startswith("fit_type")
    )
    assert "(config)" in fit_line  # ssp_config sets fit_type explicitly
    ext_line = next(
        line for line in report.splitlines() if line.strip().startswith("ext_method")
    )
    assert "(default)" in ext_line


def test_settings_summary_marks_flag_sources():
    from dscim_cil.config import settings_summary

    config = apply_selectors(ssp_config(), sectors=("AMEL_m0",))
    report = settings_summary(config, sources={"sweep.sectors": "flag"})
    sector_line = next(
        line for line in report.splitlines() if line.strip().startswith("sector ")
    )
    assert "(flag)" in sector_line


def test_effective_settings_without_config_shows_requirements():
    from dscim_cil.config import effective_settings

    rows = {name: (value, origin) for name, value, origin in effective_settings(None)}
    assert rows["eta"] == (1.421158116, "required: you must set this")
    assert rows["fit_type"][1] == "default"
    assert rows["scc_quantiles"][1] == "dead"
    assert rows["geography"] == (None, "default")


def test_config_provenance_covers_defaults():
    from dscim_cil.config import config_provenance

    provenance = config_provenance(ssp_config())
    assert provenance["ext_method"] == "default"
    assert provenance["eta"] == "config"
    assert provenance["weitzman_parameter"] == "default"


def test_scc_validation_rules():
    config = rff_config()
    config["scc"] = {"output": "/o", "collapse": "mean", "deflator": 1.0}
    message = errors_of(config)  # save_files lacks the uncollapsed pair
    assert "uncollapsed_marginal_damages" in message

    config = rff_config()
    config["runs"][DEFAULT_RUN]["save_files"] = [
        "uncollapsed_marginal_damages",
        "uncollapsed_discount_factors",
    ]
    config["scc"] = {"output": "/o", "collapse": "certainty_equivalent"}
    message = errors_of(config)
    assert "global_consumption_no_pulse" in message

    config = rff_config()
    config["runs"][DEFAULT_RUN]["save_files"] = [
        "uncollapsed_marginal_damages",
        "uncollapsed_discount_factors",
    ]
    config["scc"] = {"output": "/o", "collapse": "mean", "inputs": "/x"}
    assert "unknown scc key" in errors_of(config)


def test_gas_conversions_replaces_conversion_file():
    config = rff_config()
    del config["climate"]["damages_pulse_conversion_path"]
    config["climate"]["gas_conversions"] = {"CO2_Fossil": 2.72916487e-10}
    assert validate_config(config) == []


def test_gas_conversions_and_file_are_exclusive():
    config = rff_config()
    config["climate"]["gas_conversions"] = {"CO2_Fossil": 1e-10}
    assert "exactly one" in errors_of(config)
    del config["climate"]["damages_pulse_conversion_path"]
    del config["climate"]["gas_conversions"]
    assert "exactly one" in errors_of(config)


def test_gas_conversions_must_cover_selected_gases():
    config = rff_config()
    del config["climate"]["damages_pulse_conversion_path"]
    config["climate"]["gas_conversions"] = {"CH4": 2.5e-08}
    message = errors_of(config)
    assert "CO2_Fossil" in message
    config["climate"]["gas_conversions"] = {"CO2_Fossil": -1.0}
    assert "positive" in errors_of(config)
