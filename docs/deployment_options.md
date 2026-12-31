# Free deployment options

**Status:** nothing is deployed and no account is connected. Every option needs approval.

Checked in official documentation on 2026-12-30. Free plans can change or end at any time.

## API

| Option | Free plan | Restrictions | Fit |
|---|---|---|---|
| [Render](https://render.com/docs/free) | 750 instance hours a month, 512 MB memory | Sleeps after 15 minutes and takes about a minute to wake; files are lost on restart; not for production | **First choice for a demo** |
| [Vercel Hobby](https://vercel.com/docs/plans/hobby) | 1 million calls and 4 CPU hours a month | [Python bundle limit 500 MB](https://vercel.com/docs/functions/runtimes/python); no permanent local files | Alternative |
| [Hugging Face Spaces](https://huggingface.co/docs/hub/spaces-overview) | CPU hardware is free | Creating a Docker Space needs a paid plan | Excluded |
| [Google Cloud Run](https://cloud.google.com/run/pricing) | Monthly free tier | Usage is counted per billing account; the need for one was not confirmed | Excluded |

Not confirmed: whether Render or Vercel ask for a card at sign-up. Stop if they do.

Render is the first choice because it runs a normal FastAPI process. Memory is tight, so
the API should serve small, precomputed results instead of loading all transactions. Its
memory use has not been measured.

## Dashboard

Looker Studio is now called Data Studio in Google's documentation. The standard version is
[free](https://docs.cloud.google.com/looker/docs/studio). Avoid the Pro trial, which starts
billing automatically.

| Data source | Cost | Limits |
|---|---|---|
| [CSV upload](https://docs.cloud.google.com/looker/docs/studio/upload-csv-files-to-looker-studio) | Free | 100 MB per dataset, 2 GB per user; refreshed by hand |
| [BigQuery](https://docs.cloud.google.com/looker/docs/studio/connect-to-google-bigquery) | Documentation asks for a project **with a billing account** | Conflicts with zero cost |

**Plan:** upload small aggregated CSV files without customer IDs. Whether a Sandbox project
works with the BigQuery connector is not verified.

## Warehouse

See [BigQuery Sandbox](bigquery_sandbox.md). DuckDB has no usage limits or expiry.

## Documentation

Keep it as Markdown in the repository. GitHub Pages on the free plan is only listed for
[public repositories](https://docs.github.com/en/get-started/learning-about-github/githubs-plans).

## Order of work

1. Process the real dataset and settle the business rules.
2. Export the KPIs with `python -m analytics.export` and check them against the report.
3. Build the FastAPI service in `api/`, including its Swagger page, and test it in a
   codespace on a private port.
4. Create the dashboard from aggregated CSV files, after approval to upload them.
5. Measure the API's memory use, then deploy after approval. A deployed API is public
   unless access control is added.
