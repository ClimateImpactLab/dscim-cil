"""Compose SCCs from uncollapsed run outputs.

The SCC is the year-summed product of one run's uncollapsed marginal
damages and another run's uncollapsed discount factors, deflated and
collapsed over the uncertainty dimension. ``scc.marginal_damages_from``
and ``scc.discount_factors_from`` name the two runs (both default to the
single run of a ``menu:`` config), e.g. single-region damages against
globe discounting. Needs xarray but not dscim.
"""

import os

import xarray as xr

from dscim_cil.config import Run, output_path, scc_output_path, scc_pairs

__all__ = ["compose"]


def _only_var(dataset: xr.Dataset) -> xr.DataArray:
    """The dataset's single data variable.

    dscim's save decorator names the variable of a saved array after the
    artifact (decorators.py:37).
    """
    names = list(dataset.data_vars)
    return dataset[names[0]]


def _collapse_dim(data: xr.DataArray) -> str | None:
    for candidate in ("runid", "simulation"):
        if candidate in data.dims:
            return candidate
    return None


def _open_product(config: dict, run: Run, product: str) -> tuple[str, xr.DataArray]:
    path = output_path(config, run, product)
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"{path} is missing; run `dscim-cil run` for run {run.label!r} "
            f"(with {product} in its save_files) first"
        )
    return path, _only_var(xr.open_dataset(path))


def compose(config: dict, runs: list[Run] | None = None) -> list[str]:
    """Compose, deflate, and collapse SCCs for every damages run.

    Each SCC is the sum over years of the marginal-damages run's
    uncollapsed marginal damages times the discount-factors run's
    uncollapsed discount factors (see ``scc_pairs``), multiplied by
    ``scc.deflator``, then collapsed per ``scc.collapse`` (``mean``,
    ``certainty_equivalent``, or ``none``).

    Two fixed steps come before the product. The factors are selected
    with ``scc.discount_factors_sel`` (xarray ``sel``; a list keeps the
    dimension, a scalar drops it and so broadcasts over the damages'
    values of it). A scalar ``region`` coordinate on the damages, which
    dscim leaves under ``individual_region``, becomes a length-one
    dimension.

    Writes one file per damages run at ``scc_output_path``. Returns one
    status line per file. Raises FileNotFoundError when a run output is
    missing and ValueError when the collapse cannot be applied.
    """
    scc_config = config["scc"]
    deflator = scc_config.get("deflator", 1.0)
    collapse = scc_config.get("collapse", "none")
    selection = scc_config.get("discount_factors_sel") or {}

    lines = []
    for damages_run, factors_run in scc_pairs(config, runs):
        damages_file, damages = _open_product(
            config, damages_run, "uncollapsed_marginal_damages"
        )
        _, factors = _open_product(config, factors_run, "uncollapsed_discount_factors")
        if selection:
            factors = factors.sel(**selection)
        if "region" in damages.coords and "region" not in damages.dims:
            damages = damages.expand_dims("region")
        scc = (damages * factors).sum("year") * deflator

        if collapse == "mean":
            dim = _collapse_dim(scc)
            if dim is None:
                raise ValueError(
                    f"scc.collapse mean found no uncertainty dimension "
                    f"(runid or simulation) in {damages_file}; dims: "
                    f"{list(scc.dims)}"
                )
            scc = scc.mean(dim)
        elif collapse == "certainty_equivalent":
            scc = _certainty_equivalent(config, factors_run, scc)

        target = scc_output_path(config, damages_run)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        scc.to_dataset(name="scghg").to_netcdf(target)
        lines.append(f"completed: {target}")
    return lines


def _certainty_equivalent(config: dict, run: Run, scc: xr.DataArray) -> xr.DataArray:
    """Collapse runid with the consumption-adjusted mean.

    Weights each draw by ``(gcnp / pop) ** -eta`` at the pulse year,
    normalized to mean one, then averages
    (dscim-facts-epa scghg_utils.py:352-357). ``gcnp`` is
    global_consumption_no_pulse from ``run``, the discount-factors run.
    """
    if "runid" not in scc.dims:
        raise ValueError(
            "scc.collapse certainty_equivalent follows the EPA rff formula "
            "and needs a runid dimension; use collapse: mean for "
            "simulation-based runs"
        )
    _, gcnp = _open_product(config, run, "global_consumption_no_pulse")

    econ_path = config["econ"]["path"]
    econ = (
        xr.open_zarr(econ_path)
        if econ_path.endswith("arr")
        else xr.open_dataset(econ_path)
    )
    pop = econ["pop"].sel(year=run.pulse_year).sum("region")

    consumption_pc = (gcnp / pop).sel(year=run.pulse_year)
    weight = consumption_pc ** (-run.eta)
    adjustment = weight / weight.mean("runid")
    return (adjustment * scc).mean("runid")
