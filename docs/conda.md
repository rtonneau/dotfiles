[← Back to the README](../README.md)

# Conda environments

An **Env spec** is a hand-curated `conda/envs/<name>.yml` that lists only an
environment's direct dependencies (conda-forge, with pip as fallback). It is
the source of truth used to rebuild that environment on another machine.

A **Tracked env** is a conda environment that has an Env spec committed in this
repo. Environments without a spec are local-only and not tracked.

## Workflow

**On your development machine:**

1. Create a new conda environment or modify an existing one.
2. Draft a spec from it: `machine conda draft --name <name>` (an existing spec
   is never overwritten unless you add `--force`; it is then moved to
   `<name>.yml.bak.<timestamp>`)
3. Review and trim the spec file (`conda/envs/<name>.yml`). Remove anything
   unnecessary; check the channels column with `conda env create --dry-run -f conda/envs/<name>.yml`.
4. Commit the spec.

**On another machine:**

1. Pull the updated repo.
2. Restore all tracked environments: `machine conda restore`
3. To sync changes to an existing environment: `machine conda restore --update`
   (adds missing packages, never removes any). Limit either command to some
   envs with `--name GEANT4,mpa3kit`; preview with `--dry-run`.
4. To Reinstall an environment from scratch:
   `machine conda restore --name <name> --reinstall` (requires `--name`, can't be
   combined with `--update`). The old environment is kept as `<name>__old` until
   the new one is created; if creation fails, the half-built one is removed and
   the old environment is restored.

On a fresh Anaconda install, restore stops with `[FAIL] the 'defaults' channel
is configured`. Run it once as `machine conda restore --fix-channels`: it
removes `defaults` from every `.condarc` that lists it, adds `conda-forge` and
sets `channel_priority strict`, then restores. This changes conda's config for
the whole machine, so plain `conda install` goes conda-forge-only too.

## On Linux and macOS

Use the raw conda commands instead of PowerShell scripts:

```bash
# Create a new environment from a spec
conda env create -f conda/envs/<name>.yml

# Update an existing environment
conda env update -n <name> -f conda/envs/<name>.yml

# Rebuild an environment from scratch
conda env remove -n <name> -y
conda env create -f conda/envs/<name>.yml
```

## Channels and pip fallback

Specs use conda-forge as the primary channel with `nodefaults` to keep solves
predictable. If a package isn't on conda-forge, it falls back to pip. To
verify, inspect the channel column in `conda env create --dry-run -f <spec>`.

`nodefaults` in a spec is not enough on its own: when a `.condarc` lists
`defaults`, conda still checks Anaconda's channels and fails with
`CondaToSNonInteractiveError`. On Linux and macOS, remove it by hand:
`conda config --remove channels defaults` (add `--file <path>` if
`conda config --show-sources` shows it in another file), then
`conda config --add channels conda-forge` and
`conda config --set channel_priority strict`.

Some packages in the specs are local editable installs, listed as trailing
comments in the `.yml` files. After creating the environment, install them
manually:

```bash
pip install -e <path-to-package>
```
