"""The GitHub texts of the update pipeline: the candidate issue and the review PR.

Step 1.5: screened.csv -> issue text. Every candidate is a checkbox, grouped by the
LLM's decision (include, unsure, exclude); the supervisor ticks the papers to include.
Step 2:   the ticked DOIs back out of the issue (GitHub's event file), and the text
of the pull request that carries the categorised studies.

Usage:
  python git_actions_scripts/candidate_issue.py screened.csv --out issue.md
  python git_actions_scripts/candidate_issue.py --ticked "$GITHUB_EVENT_PATH" --out dois.txt
  python git_actions_scripts/candidate_issue.py --pr-body categorised.csv --issue 7 --run-url URL --out pr.md
  python git_actions_scripts/candidate_issue.py --selfcheck

Writes nothing when screened.csv has no candidates or no box is ticked, so the
workflow can skip the next steps.
"""
import argparse
import json
import os
import re

import pandas as pd

GROUPS = [('include', 'Include'), ('unsure', 'Unsure'), ('exclude', 'Exclude')]
MAX_BODY = 60000  # GitHub allows 65536 characters per issue body
NO_TEXT = r'^no full text, only title and abstract(; )?'  # categorise_proposed.py's flag
DOI_LINK = re.compile(r'^\s*- \[[xX]\] .*?\(https://doi\.org/([^)\s]+)\)', re.M)


def esc(text):
    """Keep titles and reasons from being read as Markdown or HTML."""
    return re.sub(r'([\\`*_\[\]<>#|])', r'\\\1', ' '.join(str(text).split()))


def line(row, with_reason=True):
    meta = ', '.join(v for v in (esc(row['venue']), row['date']) if v)
    link = (f'[{row["doi"]}](https://doi.org/{row["doi"]})' if row['doi']
            else f'{row["url"]} (no DOI, cannot be extracted automatically)')
    text = f'- [ ] **{esc(row["title"])}** ({meta}) · {link}'
    if row.get('similar_to'):
        text += f'\n  ⚠️ similar title to corpus study {row["similar_to"]}'
    if with_reason and row['reason']:
        location = f' *Location guess: {esc(row["location_guess"])}*' if row.get('location_guess') else ''
        text += f'\n  > {esc(row["reason"])}{location}'
    return text


def body(df, with_reasons=True):
    counts = ', '.join(f'{n} from {source}' for source, n in df['source'].value_counts().items())
    parts = [f'**{len(df)} new candidates** ({counts}), screened by the LLM against the inclusion criteria.',
             '',
             'Tick every paper that should go into EarXplore, whatever the LLM decided, '
             'then add the label **`accepted`** to this issue.',
             '',
             'ACM\'s site blocks the bot, so ACM papers are otherwise categorised from title and abstract only. '
             'For full text, drag the PDF into a comment here before adding the label (only PDFs that may be shared, '
             'e.g. CC-BY). It is matched by the DOI printed in the PDF, or write the DOI in the same comment.']
    for decision, heading in GROUPS:
        group = df[df['decision'] == decision]
        if group.empty:
            continue
        lines = [line(row, with_reasons or decision != 'exclude') for _, row in group.iterrows()]
        if decision == 'exclude':  # collapsed: usually the largest and least interesting group
            parts += ['', f'<details><summary><b>{heading} ({len(group)})</b></summary>', '', *lines, '', '</details>']
        else:
            parts += ['', f'### {heading} ({len(group)})', '', *lines]
    return '\n'.join(parts) + '\n'


def render(df):
    text = body(df)
    # ponytail: on a huge backfill, drop the exclude reasons first; split into several issues if ever needed
    return text if len(text) <= MAX_BODY else body(df, with_reasons=False)[:MAX_BODY]


def ticked_dois(issue_body):
    """The DOIs of the ticked checkboxes, for step 2."""
    return list(dict.fromkeys(doi.lower() for doi in DOI_LINK.findall(issue_body or '')))


def pr_body(categorised, review, issue, run_url):
    """Text of the PR with the categorised studies: what to check and how to go on."""
    # "no full text" is on every field of a study without PDF; the Extraction column says that once
    flags = review['flag'].str.replace(NO_TEXT, '', regex=True) if len(review) else pd.Series(dtype=str)
    flagged = review[flags != ''].groupby('ID').size() if len(review) else pd.Series(dtype=int)
    lines = [f'{len(categorised)} studies ticked in #{issue}, with metadata and categories filled in automatically.',
             '',
             '| ID | Study | Flagged fields | Extraction |',
             '|---|---|---|---|']
    for _, row in categorised.iterrows():
        extraction = esc(re.sub(r', save it as \S+', '', row.get('flags', ''))) or 'ok'
        lines.append(f'| {row["ID"]} | [{esc(row["Title"])}](https://doi.org/{row["doi"]}) '
                     f'| {flagged.get(row["ID"], 0)} | {extraction} |')
    lines += ['',
              '**How to review**',
              f'1. Download `review-issue-{issue}` from the [workflow run]({run_url}) (bottom of the page): '
              'one line per field with the value, the evidence quote from the paper and why it was flagged.',
              '2. Correct values in `datasets/candidates/accepted/categorised.csv` '
              '(Files changed → ⋯ → Edit file), and delete the rows of studies that should not go in.',
              '3. Add the label **`ready`** to this PR. The studies are then merged into data.csv and bibtexs.bib.',
              '',
              'The IDs are provisional: at the merge, the studies are numbered after the last study in data.csv.',
              '',
              'Studies without full text ("no open-access PDF" in Extraction) were categorised from title and abstract only, '
              'so check them more closely. To categorise them from the full text instead, attach their PDFs '
              f'in a comment on #{issue}, then remove and add the label `accepted` there again. '
              'This reruns the whole batch and replaces this branch, so do it before correcting values.']
    return '\n'.join(lines) + '\n'


def selfcheck():
    df = pd.DataFrame([
        dict(source='ACM-DL', doi='10.1145/1', title='Ear *Taps*', venue='CHI', date='2026-11-01',
             url='', similar_to='', decision='include', reason='Touch on the earbud.', location_guess='Ear and Earable'),
        dict(source='ACM-DL', doi='10.1145/2', title='Hearing aids', venue='', date='2026-11-02',
             url='', similar_to='', decision='exclude', reason='No interaction.', location_guess=''),
        dict(source='Springer', doi='', title='No DOI paper', venue='', date='', url='https://x.org/1',
             similar_to='12', decision='unsure', reason='', location_guess=''),
    ])
    text = render(df)
    assert '**3 new candidates** (2 from ACM-DL, 1 from Springer)' in text
    assert text.index('### Include') < text.index('### Unsure') < text.index('<summary><b>Exclude')
    assert r'Ear \*Taps\*' in text and 'similar title to corpus study 12' in text
    assert 'no DOI, cannot be extracted' in text
    assert ticked_dois(text) == []
    ticked = text.replace('- [ ] **Ear', '- [x] **Ear').replace('- [ ] **Hearing', '- [X] **Hearing')
    assert ticked_dois(ticked) == ['10.1145/1', '10.1145/2']
    assert len(render(pd.concat([df] * 400))) <= MAX_BODY
    assert ticked_dois(ticked + ticked) == ['10.1145/1', '10.1145/2'] and ticked_dois(None) == []

    categorised = pd.DataFrame([
        dict(ID='142', Title='Ear Taps', doi='10.1145/1', flags=''),
        dict(ID='143', Title='Hearing', doi='10.1145/2',
             flags='no open-access PDF downloadable, save it as pdfs/10.1145_2.pdf')])
    review = pd.DataFrame([dict(ID='142', flag='new value: X'), dict(ID='142', flag=''),
                           dict(ID='142', flag='quote not found'),
                           dict(ID='143', flag='no full text, only title and abstract'),
                           dict(ID='143', flag='no full text, only title and abstract; new value: Y')])
    text = pr_body(categorised, review, 7, 'https://run')
    assert '| 142 | [Ear Taps](https://doi.org/10.1145/1) | 2 | ok |' in text
    assert '| 143 | [Hearing](https://doi.org/10.1145/2) | 1 | no open-access PDF downloadable |' in text, text
    assert 'review-issue-7' in text and '(https://run)' in text
    print('self-check ok')


def write(path, text):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('screened', nargs='?', help='screened.csv from screen_candidates.py')
    parser.add_argument('--out', default='issue.md')
    parser.add_argument('--ticked', metavar='EVENT_JSON', help='write the ticked DOIs of the labelled issue')
    parser.add_argument('--pr-body', metavar='CATEGORISED_CSV', help='write the PR text (needs <name>_review.csv)')
    parser.add_argument('--run-url', default='', help='link to the workflow run, for --pr-body')
    parser.add_argument('--issue', default='?', help='number of the candidate issue, for --pr-body')
    parser.add_argument('--selfcheck', action='store_true')
    args = parser.parse_args()

    if args.ticked:
        with open(args.ticked, encoding='utf-8') as f:
            dois = ticked_dois(json.load(f)['issue']['body'])
        if dois:
            write(args.out, '\n'.join(dois) + '\n')
        print(f'{len(dois)} ticked papers')
        raise SystemExit
    if args.pr_body:
        rows = pd.read_csv(args.pr_body, dtype=str, keep_default_na=False)
        review = pd.read_csv(os.path.splitext(args.pr_body)[0] + '_review.csv', dtype=str, keep_default_na=False)
        write(args.out, pr_body(rows, review, args.issue, args.run_url))
        raise SystemExit
    if args.selfcheck or not args.screened:
        selfcheck()
        raise SystemExit
    screened = pd.read_csv(args.screened, dtype=str, keep_default_na=False)
    if screened.empty:
        print('no candidates, no issue')
        raise SystemExit
    with open(args.out, 'w', encoding='utf-8') as f:
        f.write(render(screened))
    print(f'{len(screened)} candidates written to {args.out}')
