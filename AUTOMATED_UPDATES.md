# Automated study updates: a recipe

EarXplore finds, screens, categorises and merges new studies with four GitHub Actions workflows.
People decide at two points: **which papers go in** (tick them in an issue) and **whether the
categories are right** (review a pull request). Everything else runs by itself.

```mermaid
flowchart LR
  A[Weekly search<br/>Mon 05:00 UTC] --> B[LLM screening] --> C{{Candidate issue<br/>tick papers}}
  C -- label accepted --> D[Extract metadata<br/>+ open-access PDF] --> E[LLM categorisation] --> F{{Review PR<br/>correct values}}
  F -- label ready --> G[Merge into<br/>data.csv + bibtexs.bib]
  G -- merge the PR --> H[Update matrices] --> I[Website]
```

| Workflow | Starts when | Result |
|---|---|---|
| **Weekly Candidates** (`weekly-candidates.yml`) | Mondays 05:00 UTC, or *Run workflow* by hand | Issue "New candidates …" with one checkbox per paper, grouped Include / Unsure / Exclude |
| **Categorise Accepted Candidates** (`categorise-accepted.yml`) | Label `accepted` on that issue | Pull request "New studies from #N" with the categorised studies |
| **Merge Reviewed Studies** (`merge-studies.yml`) | Label `ready` on that PR | Studies added to `data.csv` and `bibtexs.bib` on the PR branch, plus a report |
| **Update Similarity Matrices** (`update-matrices.yml`) | The PR is merged into `master`, or *Run workflow* by hand | Similarity, embedding, co-author and citation files recomputed and committed |

---

## One-time setup

All under the repository's **Settings**.

1. **Actions → General → Workflow permissions:** choose *Read and write permissions* and tick
   *Allow GitHub Actions to create and approve pull requests* (step 2 opens a PR).
2. **Secrets and variables → Actions → Secrets:**

   | Secret | Needed for | Notes |
   |---|---|---|
   | `LLM_API_URL` | screening, categorisation | KIT KI-Toolbox: `https://ki-toolbox.scc.kit.edu/api/v1/chat/completions` |
   | `LLM_API_KEY` | screening, categorisation | KI-Toolbox → Settings → Account → API key; a service account is best for permanent use |
   | `GEMINI_API_KEY` | matrices | embeddings of new abstracts |
   | `SPRINGER_API_KEY` | search, extraction | without it Springer is skipped |
   | `IEEE_API_KEY` | search, extraction | without it IEEE is skipped; the key must be activated by IEEE |
   | `OPENALEX_API_KEY` | search, extraction, matrices | optional, higher rate limits |
   | `PDF_REPO_TOKEN` | extraction | optional, reads the private PDF repository ([setup](#papers-without-an-open-access-pdf)) |

3. **Secrets and variables → Actions → Variables:**

   | Variable | What it is |
   |---|---|
   | `LLM_MODEL_SCREENING` | KI-Toolbox model with the screening prompt built in (e.g. `screenbot`) |
   | `LLM_MODEL_INTERACTION`, `_PERFORMANCE`, `_SENSING`, `_STUDY`, `_DEVICE`, `_MOTIVATIONS` | optional: a KI-Toolbox model per panel with its own prompt |
   | `LLM_MODEL_CATEGORISATION` | plain model (e.g. `alias.medium-local`) for every panel without its own model |
   | `PDF_REPO` | optional: the private PDF repository, e.g. `OpenEarable/earXplore-pdfs` |

   Either set `LLM_MODEL_CATEGORISATION` or a model for every panel. Do **not** reuse EarBot's
   model: `LLM_MODEL` is only for the chatbot on the web server.
4. **Issues → Labels → New label:** create `accepted`. (`candidates` and `ready` are created by
   the workflows.)
5. **Test:** Actions → *Weekly Candidates* → *Run workflow*. After a few minutes an issue appears
   (or the log says there were no new papers).

---

## The weekly routine

### 1. Monday: read the candidate issue

The issue lists every new paper with the LLM's decision, its reason and a guess for the
*Location* category. ⚠️ marks a title very similar to a study already in EarXplore.
Papers shown once are remembered (`datasets/candidates/seen.csv`) and not shown again.

### 2. Tick the papers to include, then add the label `accepted`

Tick whatever should go in, regardless of the LLM's decision. Unticked papers are simply ignored.
For ticked ACM papers, upload their PDFs to the private PDF repository first (see
[Papers without an open-access PDF](#papers-without-an-open-access-pdf)).
Adding `accepted` starts step 2; after it finishes, the issue gets a comment with the PR link.
Larger batches take a while (the job limit is 3 hours).

### 3. Review the pull request

The PR description has a table: one row per study, with the number of flagged fields and any
extraction problem (e.g. *no open-access PDF*: categorised from title and abstract only, check it
more closely).

1. Open the workflow run linked in the PR and download **`review-issue-N`** (bottom of the page).
   It lists every field with the value, the evidence quote from the paper and why it was flagged
   (new value, quote not found, contradiction between panels, …).
2. Correct values in `datasets/candidates/accepted/categorised.csv`: *Files changed* → ⋯ →
   *Edit file*. Delete the rows of studies that should not go in. Use `N/A` where nothing applies;
   empty cells are refused.
3. Keywords marked *generated by OpenAlex* are not the authors' own; check them.

The IDs in the PR are provisional. Final IDs are assigned at the merge.

### 4. Add the label `ready`

The studies are checked and appended to `data.csv` and `bibtexs.bib` on the PR branch; a comment
shows what was added and what to double-check. If a check fails, the comment says **Merge
refused** with the reasons and the label is removed: fix the CSV and add `ready` again.

### 5. Merge the pull request

Look at the diff, then merge. *Update Similarity Matrices* starts automatically and commits the
recomputed files a few minutes later. The live website shows the new studies once the server runs
the updated `master`.

---

## Searching a specific period

Actions → *Weekly Candidates* → *Run workflow*:

- **since:** first publication date, `YYYY-MM-DD`. Empty = 30 days ago.
- **until:** last publication date, `YYYY-MM-DD`. Empty = today.

The issue title then names the period. Papers that were already shown in an earlier issue are
skipped, so overlapping periods are harmless. For a large backfill, expect a long issue.

---

## When something goes wrong

| What you see | Why | What to do |
|---|---|---|
| No issue on Monday | No new papers (the log says *No new candidates* or *0 papers found*), or GitHub paused the schedule after a long time without activity | Check the run under Actions; if the workflow shows as disabled, enable it |
| Run fails with `set LLM_MODEL_SCREENING …` | Variable missing | Setup step 3 |
| Comment *No paper is ticked* | `accepted` was added without ticks | Tick papers, add `accepted` again |
| Categorisation fails with `set LLM_MODEL_CATEGORISATION …` | No categorisation model | Setup step 3 |
| LLM errors (429, timeouts, *Model not found*) | KI-Toolbox rate limit, or the model was renamed or deleted | Check the model name in the KI-Toolbox; re-add the label later |
| Comment **Merge refused** | Empty cells, a DOI already in EarXplore, a missing BibTeX entry, … | Fix `categorised.csv`, add `ready` again |
| **Merge refused**: conflicts with `master` | Another review PR changed `data.csv` in the meantime | Resolve the conflict in the PR, add `ready` again. Merge each PR soon after `ready` |
| Label added, nothing happens | The label is not spelled exactly `accepted` / `ready`, or the PR branch is older than the workflow | Remove and add the label again. *Re-run* on a failed run reuses the old code; a new label starts fresh |
| Matrices not updated after the merge | *Update Similarity Matrices* failed (e.g. `GEMINI_API_KEY`) | Fix it, then start it by hand under Actions |

---

## Papers without an open-access PDF

Only published versions and accepted manuscripts are read, never preprints. ACM papers are free to
read (CC-BY), but `dl.acm.org` answers scripts with a bot check (HTTP 403), so the workflow cannot
download them. Without a PDF a paper is categorised from title and abstract only.

**Upload the PDF to the private PDF repository.** Open the paper's DOI link, download the PDF and
upload it to the private repository (*Add file → Upload files*), before adding `accepted`.
The workflow reads every PDF there; nothing of it is published.

- Any file name and folder. The PDF is matched by the DOI printed on its first pages (ACM, IEEE
  and Springer print it). If it has none, name the file `<DOI with / replaced by _>.pdf`.
- PDFs may stay in the repository; they are only used for ticked papers.
- PDFs added after the run: upload them, then remove and add `accepted` again. This reruns the
  batch and replaces the PR branch, so do it before correcting values in the PR.
- Do not attach PDFs to the candidate issue: issue attachments of a public repository are public.

One-time setup of the PDF repository:

1. Create a **private** repository, e.g. `OpenEarable/earXplore-pdfs`, and add everyone who
   uploads PDFs to it.
2. Create a fine-grained personal access token: *Repository access:* only that repository,
   *Permissions → Contents:* read-only. (It expires; renew it when the log says the checkout failed.)
3. In EarXplore's *Settings → Secrets and variables → Actions*: secret `PDF_REPO_TOKEN` = the
   token, variable `PDF_REPO` = `OpenEarable/earXplore-pdfs`.

Without `PDF_REPO`, or if the checkout fails, step 2 runs as before without these PDFs.

**Or run step 2 locally** (PDFs and extracted texts are never committed):

```bash
# DOIs one per line in dois.txt; PDFs with any name in ~/papers (or as pdfs/<DOI with / as _>.pdf)
python git_actions_scripts/extract_studies.py dois.txt --out proposed.csv --pdf-inbox ~/papers
python git_actions_scripts/categorise_proposed.py proposed.csv --out categorised.csv
```

Then copy `categorised.csv` and `proposed.bib` into `datasets/candidates/accepted/` on the review
PR's branch. The local run reads the same settings from `.env` as the workflows read from secrets
and variables.

---

## Running the steps locally

Every script has `--help` and a `--selfcheck`.

```bash
python git_actions_scripts/search_candidates.py --since 2026-01-01 --until 2026-03-31 --out candidates.csv
python git_actions_scripts/screen_candidates.py candidates.csv --no-system-prompt --out screened.csv
python git_actions_scripts/extract_studies.py dois.txt --out proposed.csv
python git_actions_scripts/categorise_proposed.py proposed.csv --out categorised.csv
python git_actions_scripts/merge_studies.py categorised.csv proposed.bib
python git_actions_scripts/update_similarity_matrices_and_author_connections.py
```

## Good to know

- **Citations** come from the reference lists in OpenAlex. Studies without a DOI or without a
  reference list there get no outgoing links.
- **Co-authors** are read from `bibtexs.bib`.
- **Vocabulary:** the LLM may only use values that already exist in `data.csv` (plus flagged new
  ones), so typos in `data.csv` spread. Fix them there.
- **Copyright:** PDFs and full texts never enter this repository; uploaded PDFs stay in the
  private PDF repository. The review download contains
  short quotes from the papers and is deleted after 30 days.
