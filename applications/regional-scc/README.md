# Replication of regional-scc using dscim-cil

Step 3 of [regional-scc](https://github.com/ClimateImpactLab/regional-scc), [`data/SCCs/3_ir_sccs.py`](https://github.com/ClimateImpactLab/regional-scc/blob/5a390c2/data/SCCs/3_ir_sccs.py), run through `dscim-cil run` and `dscim-cil scc`. It computes an SCC for five impact regions (USA.14.608, ARG.1.11, DEU.1.1.3, IND.21.317.1249, EGY.11) with sector CAMEL_m0_c0.22, pulse year 2020, the adding_up recipe with euler_ramsey discounting, eta 1.0 and rho 0.0001, SSP2 to SSP4, ssp245 and ssp370, and five Weitzman parameters.

Each SCC pairs two dscim runs, which the config names. `damages` uses geography ir for a single region and reads regional-scc's own coefficients from `integration_country/CAMEL_m0_c0.22`, saving the uncollapsed marginal damages. `discounting` uses geography globe, reads the integration run's coefficients, and saves the uncollapsed discount factors that every region shares. `dscim-cil scc` then sums marginal damages times discount factors over the years, the way the script does.

## ir_sccs.yml

The config the 2026-12-03 jobs ran, with the absolute `/project/cil` paths kept, so it is for someone with access to Midway3 and off the cluster every input it names shows up as missing. Validation, the plan and the option catalogue still work from the config alone. It names no region: each array task supplies its own with `-c runs.damages.individual_region=REGION`. It is byte for byte the file staged as `scripts/regional.dscim-cil.yaml` for those jobs. `paths.results` and `scc.output` point at the replication directory, so a run of your own needs overrides.

## fixture_ir_sccs.yml

The same formula, the same two runs, the same sweep and the same `scc` block over tiny generated inputs, so it finishes in seconds anywhere. Its numbers are not regional-scc's SCCs. Every line that differs from `ir_sccs.yml` is marked in the file: the input paths, and three settings that follow from what the generated inputs carry, which are SSP2 and SSP3 only, scenarios rcp45 and rcp85, and models m1 and m2, so the selection on the discount factors names m1 in place of IIASA GDP. `tests/fixture_factory.py` generates them rather than the repository shipping them: an econ zarr with two impact regions (r1, r2), region-indexed coefficients with temperature and GMSL terms, globe coefficients, FaIR temperature and GMSL files, and a two-row country mapping csv.

## regional_scc.ipynb

Inspects `ir_sccs.yml`, runs `fixture_ir_sccs.yml` from inputs to SCC, and gives the cluster comparison. Under half a minute on a laptop, no cluster access needed.

## Reference run

`baseline/regional-scc/2026-11-12`, the validation of the 2026-11-11 baseline. Its `scripts/3_ir_sccs.py` comes from regional-scc at 5a390c2 by way of that baseline, adapted to the integration branch. It ran as an array of five tasks, one region each, in `envs/dscim-regions-integration` with dscim 9e0d6180 on `integrate-reduce-etas-generalize-df-fit` and Python 3.12, and matched the 2026-11-11 baseline at rtol 1e-6.

That script writes 15 files under `ir_sccs_eta1.0/CAMEL_m0_c0.22/regions/`. Eleven of them come from step 3: per region the SCC and the marginal damages for SSP2 and IIASA GDP, plus the globe discount factors for SSP2 and IIASA GDP once. The other four come from step 1, `1_ir_damage_functions`, which fits the regional coefficients and stays outside dscim-cil. This config reads those coefficients as an input.

## Environment

dscim is pinned to [072f27d424b20da6771447371c6d02e08dc6642e](https://github.com/ClimateImpactLab/dscim/commit/072f27d424b20da6771447371c6d02e08dc6642e) on [integrate-reduce-etas-generalize-df-fit](https://github.com/ClimateImpactLab/dscim/tree/integrate-reduce-etas-generalize-df-fit), in the `run` extra of `pyproject.toml`. Its code is identical to a4a67d5f, the commit the cluster env was built with and the jobs ran, which a later rewrite of the branch's commit messages and CHANGELOG replaced. The reference ran 9e0d6180, a commit lost to an earlier history rewrite; on the code this config reaches, it differs from the pin only in comments.

The cluster env, `envs/dscim-cil-regional-a4a67d5f`, is separate from the labor one. It takes labor's pin set and moves the six packages whose versions differ in the reference env to the reference's: cftime 1.6.5, scipy 1.15.2, statsmodels 0.14.4, pyogrio 0.11.1, pyproj 3.7.2 and shapely 2.1.2. Its build script fails on any version that differs from the reference env other than dscim, whose commit it checks instead.

## Jobs

Three jobs chained with `--dependency=afterok`. `regional_discounting.sbatch` runs `dscim-cil run --run discounting` once. `regional_damages.sbatch` is an array of five, one region each, running `dscim-cil run --run damages` and then `dscim-cil scc`, both with `-c runs.damages.individual_region=REGION`. `regional_compare.sbatch` runs `compare.py` against the 2026-11-12 run. Each job records its node, CPU model and AVX flags, the script hashes, the dry-run plan and sacct, and exits with the run's status, so a failure stops the chain.

## compare.py

Over the eleven step-3 files. The reference's marginal-damage and discount-factor files hold a selection of what its script read, so the same `expand_dims("region")` and selection go on the dscim-cil outputs first. Then the same dimensions and sizes, with a different dimension order reported and transposed to the reference's, every coordinate identical, and `xr.testing.assert_allclose(rtol=1e-6)` with xarray's default atol of 1e-8. Variable names are reported rather than required, since the reference calls the SCC `scc` and dscim-cil calls it `scghg`. Bytes are never compared.

It also prints the maximum absolute and relative differences, the NaN counts and the share of values equal to the last bit, which is what tells a rounding difference from an error. A region's marginal damages are the difference of two damage streams whose temperatures differ by about 1e-3 K, read from a float32 FaIR file, so they carry float32 rounding at roughly 1e-4 to 1e-3 relative. Before staging, a run of USA.14.608 on an arm64 Mac matched the reference's discount factors to 4.6e-8 but not its marginal damages and SCC: most values came out bit-identical and a scattered few were off by up to 2e-3, and upcasting only the FaIR temperatures to float64 moved the marginal damages by the same amount. On the cluster the pattern did not appear at all, so the gap was float32 rounding on a different platform rather than anything in the config.

## Discount factors

`scc.discount_factors_sel: {ssp: [SSP2], model: IIASA GDP}` is line 200 of the reference script as it stands. The ssp selection is a list, so ssp survives as a dimension. The model selection is a scalar, so the factors lose their model dimension and broadcast over both damage models, which means each region's SCC carries IIASA GDP and OECD Env-Growth and both are discounted with IIASA GDP factors. That line is the same in every commit of the script and in both baselines. dscim-cil reproduces it and does not correct it. Pairing each model with its own factors would be `discount_factors_sel: {ssp: [SSP2]}`.

## Results

All eleven step-3 files match, with dimensions and coordinates identical, `assert_allclose(rtol=1e-6)` passing and no NaN on either side. It ran dscim-cil at cf469c9 with dscim a4a67d5f.

The marginal damages of all five regions and the globe discount factors are bit-identical: largest absolute and relative difference 0, every value equal to the last bit. The SCCs, composed from those bit-identical inputs, differ by at most 7.2e-11 relative, with 11.7% to 17.6% of their values bit-identical, which is what a different summation order over year looks like and sits about four orders of magnitude inside the tolerance.

| output | max relative difference |
| --- | --- |
| USA.14.608.nc4 | 7.244e-11 |
| DEU.1.1.3.nc4 | 3.936e-12 |
| ARG.1.11.nc4 | 5.282e-15 |
| EGY.11.nc4 | 1.686e-15 |
| IND.21.317.1249.nc4 | 1.523e-15 |
| marginal damages, five regions | bit-identical |
| globe discount factors | bit-identical |

The discounting job took 53 seconds, each region task 35 seconds for the damages run and the composition together, and the comparison 6 seconds. A reference task took about a minute and peaked at 540 MB.

## Commands

The notebook, from a checkout of this repository:

```shell
uv run --extra run --group tests jupyter lab applications/regional-scc/regional_scc.ipynb
```

It writes its inputs and outputs to `applications/regional-scc/demo_data/`, which is git-ignored.

On Midway3, with dscim-cil installed with the `run` extra, the discounting run once and then each region:

```shell
dscim-cil validate ir_sccs.yml
dscim-cil run ir_sccs.yml --run discounting -c paths.results=/your/scratch/results
dscim-cil run ir_sccs.yml --run damages \
    -c runs.damages.individual_region=USA.14.608 -c paths.results=/your/scratch/results
dscim-cil scc ir_sccs.yml \
    -c runs.damages.individual_region=USA.14.608 -c paths.results=/your/scratch/results \
    -c scc.output=/your/scratch/scc
```

On a laptop reading the inputs over the mount, the discounting run took about a minute and peaked at 0.3 GB, and one region about two minutes and 0.5 GB.
