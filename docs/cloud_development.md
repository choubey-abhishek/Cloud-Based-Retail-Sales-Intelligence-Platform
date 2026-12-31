# Cloud development

For computers with little memory or storage. GitHub holds the source code, Codespaces is
the main workspace, and Colab is only for temporary experiments.

**Status:** the Codespaces configuration is prepared but has not been tested there.

Limits below were checked in official documentation on 2026-12-30 and can change.

## Where things belong

| Item | Place | In Git |
|---|---|---|
| Code, SQL, tests, documentation | GitHub | Yes |
| Dataset | `data/raw/` in the codespace | No |
| Reports and DuckDB file | `data/` in the codespace | No |
| Scratch files | `tmp/` | No |
| Credentials | Never in the repository | No |

## GitHub Codespaces

`.devcontainer/devcontainer.json` uses the Python 3.13 image with two extensions, Python
and Ruff. It installs no project packages by itself. In a new codespace, run:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
pytest
```

| Limit | Free personal account |
|---|---|
| Compute | 120 core hours a month, which is 60 hours on a 2-core machine |
| Storage | 15 GB-months |
| When used up | Blocked if no payment method is on file; **otherwise billed** beyond the quota or budget |
| Idle timeout | 30 minutes by default |
| Deletion | After 30 days of inactivity by default, including uncommitted work |

Sources: [billing](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces),
[lifecycle](https://docs.github.com/en/codespaces/about-codespaces/understanding-the-codespace-lifecycle).

To stay at zero cost:

- keep the account without a payment method, or set the Codespaces budget to 0;
- choose the 2-core machine;
- stop the codespace after work, and delete it when it is no longer needed.

Forwarded ports are private by default. Keep them private.

## Automatic checks

`.github/workflows/tests.yml` installs `requirements.txt` on a GitHub machine after each
push to any branch and runs the linter and all tests. It has read-only access to the code, uses
no secrets and handles only synthetic data. Nothing is stored on the laptop.

## Google Colab

Use it for exploration and memory-heavy model experiments.

- Free notebooks run for at most 12 hours. Resources are not guaranteed, and idle
  runtimes are deleted with their files ([FAQ](https://research.google.com/colaboratory/faq.html)).
- Start from `sales_accepted.csv`, written by `--export-csv`. It contains customer IDs, so uploading it to
  Colab needs approval. Remove the `customer_id` column if the experiment does not need it.
- Colab's Python version may differ from 3.13. Do not install this project there; pandas,
  NumPy and scikit-learn are enough for experiments.
- Clear notebook outputs before saving, because they can contain data.
- Move useful code into the project with tests. Do not keep a second copy in notebooks.

## Machine learning

Planned for `ml/`: feature engineering, training, evaluation and prediction with pandas,
NumPy and scikit-learn. Forecasts use daily totals, a few hundred rows, so training is
light. Scikit-learn will be added to `requirements.txt` with the first model.

Splits must follow time, and every model must be compared with a simple baseline such as
the same weekday of the previous week.

## Small laptops

- Edit and test in the browser, so no local `.venv` is needed. It uses about 240 MB.
- `python -m pip cache purge` removes downloaded packages.
- Never copy the dataset into several folders. Delete old `data/processed/` runs.
