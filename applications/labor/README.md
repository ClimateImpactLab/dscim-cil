# Replication of dscim-labor-2025 using dscim-cil

The labor SCC from [dscim-labor-2025](https://github.com/ClimateImpactLab/dscim-labor-2025), which it computes by calling `run_ssps`, reproduced here with `dscim-cil run`: sector labor, pulse year 2020, the adding_up recipe with constant_model_collapsed discounting, eta 2.0 and rho 0.0, SSP2 to SSP4, rcp45 and rcp85, and Weitzman parameters 0 and 0.1, from production's reduced damages.

L2 is the OLS run: an OLS damage function, SCCs collapsed under ce and median_params, and the damage function, global consumption, marginal damages and uncollapsed SCCs behind them. L3 is the quantreg run: a quantile-regression damage function and a single output, nine quantiles of the SCC across damage-function and climate uncertainty.

## L2_ols.yml

L2 with the Midway3 paths it ran with. `paths.results` is where that run wrote, so a run of your own needs an override.

## L3_quantreg.yml

L3 with the Midway3 paths it ran with, and the same note about `paths.results`.

## fixture_ols.yml

L2's settings over small generated inputs, so it finishes in seconds anywhere. Its numbers are not labor's SCC. It keeps everything except the SSP subset, since the generated inputs carry SSP2 and SSP3 only, and every other change is marked in the file, all of them input paths. Those inputs have no sea-level file, so dscim takes its temperature-only branch there, while L2 also loads the FaIR sea-level anomalies.

## labor.ipynb

Checks both configs, runs `fixture_ols.yml` from inputs to SCC, and gives the result. About half a minute on a laptop, no cluster access needed.

## Environment

dscim is pinned to [072f27d424b20da6771447371c6d02e08dc6642e](https://github.com/ClimateImpactLab/dscim/commit/072f27d424b20da6771447371c6d02e08dc6642e) on [integrate-reduce-etas-generalize-df-fit](https://github.com/ClimateImpactLab/dscim/tree/integrate-reduce-etas-generalize-df-fit), in the `run` extra of `pyproject.toml`. The reference and the Midway3 runs used earlier builds of the same branch, identical in code, and the Midway3 env kept every third-party version of the reference env.

## Comparison

Each output goes against the same file from `run_ssps`. The nc4 files need the same dimensions and coordinates and then pass `xr.testing.assert_allclose(rtol=1e-6)`. The csv files need the same columns and rows, with numeric columns inside that same relative tolerance and text columns equal. A file that exists on one side only counts as a difference, and the run metadata file dscim-cil writes is left out.

## Results

Both runs matched the reference at rtol 1e-6. L2's seven files all matched, including the uncollapsed SCCs over 94,499 simulations, and L3's single output matched. Both logs show the two expected fallbacks to the legacy store names and no errors.

## Commands

The notebook, from a checkout of this repository:

```shell
uv run --extra run --group tests jupyter lab applications/labor/labor.ipynb
```

It writes its inputs and outputs to `applications/labor/demo_data/`, which is git-ignored.

On Midway3, with dscim-cil installed with the `run` extra:

```shell
dscim-cil validate L2_ols.yml
dscim-cil run L2_ols.yml -c paths.results=/your/scratch/L2/AR6_ssp
dscim-cil run L3_quantreg.yml --allow-unsupported -c paths.results=/your/scratch/L3/AR6_ssp
```

L3 needs `--allow-unsupported` because dscim-cil lists `fit_type: quantreg` as unsupported. The flag changes nothing dscim receives. On Midway3 L3 took 41 minutes and peaked at 58 GB, and L2 peaked at 4.3 GB.
