# Dependency updates

Dependabot opens weekly pull requests for the packages in `requirements.txt`
and for the GitHub Actions used in the workflows.

## moonraker-api

The `moonraker-api` version is pinned in two files, which must match:

- `requirements.txt`: used by the tests and local development.
- `custom_components/moonraker/manifest.json`: installed by Home Assistant for
  users.

Dependabot only updates `requirements.txt`. The **Sync manifest requirement**
workflow then writes the same version to `manifest.json` and pushes the change
to the Dependabot pull request. When you bump `moonraker-api` by hand, change
`requirements.txt` and run `python3 scripts/sync_manifest.py`.

## Running CI on the synced commit

GitHub does not start CI by itself on a commit pushed with the default
`GITHUB_TOKEN`. Before merging, select **Approve workflows to run** in the pull
request, or close and reopen it if that button is not shown.

To avoid this step, add a `RELEASE_TOKEN` secret under **Settings > Secrets and
variables > Dependabot**, with `contents` write access to the repository. The
Actions secret of the same name, described in [releases.md](releases.md), is
not visible to workflows started by Dependabot.
