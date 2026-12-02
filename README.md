# repo-charts

Hand-drawn project charts (star-history style) for my repositories, refreshed by GitHub Actions.

Each chart is a small SVG committed to the repository itself, so it renders offline, works in private
repositories, and never depends on an external image host.

## How it works

A caller workflow in each repository runs on a weekly schedule (and on manual dispatch):

```yaml
name: Refresh project chart
on:
  schedule:
    - cron: "17 3 * * 1"
  workflow_dispatch:
permissions:
  contents: write
jobs:
  refresh:
    uses: hhxpoint/repo-charts/.github/workflows/refresh.yml@main
    with:
      kind: line   # line = cumulative commits, bars = file-type composition
```

The reusable workflow (`refresh.yml`) checks out the caller repository, clones this kit, installs
matplotlib, computes the metric from the repository itself, and commits
`assets/*.svg` + `assets/chart-meta.json` + the caption date in `README.md` only when the underlying
data changed.

## Metrics

| kind | data | chart |
| --- | --- | --- |
| `line` | cumulative commits per day (bot refresh commits are ignored) | line |
| `bars` | file types at `HEAD`, top 5 + Other | horizontal bars |

`assets/chart-meta.json` stores a fingerprint of the data. If the fingerprint is unchanged the workflow
exits without rendering, so weekly runs do not create empty commits.

## Render locally

```bash
git clone https://github.com/hhxpoint/pointcode && cd pointcode
python /path/to/repo-charts/render_chart.py --kind line --repo hhxpoint/pointcode
```

Requires Python 3.10+ and matplotlib 3.10.x. Fonts are rendered to outlines (SVG text as paths), so the
chart looks identical on every machine.

## Layout

- `render_chart.py` — data collection + rendering + README caption update
- `.github/workflows/refresh.yml` — reusable workflow
- `avatar.png` — the small avatar shown left of the chart title
