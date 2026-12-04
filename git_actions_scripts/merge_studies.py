"""Step 3 of the update pipeline: merge accepted studies into the database.

Input: categorised.csv from categorise_proposed.py, after the review (rejected rows
deleted, values corrected), and proposed.bib from extract_studies.py.

  1. checks: every data.csv column filled, DOIs new, a BibTeX entry per ID;
     unusual values (new vocabulary, wrong format) only give warnings
  2. renumbers the studies after the last ID in data.csv (the IDs from step 2 are
     provisional: another batch may have been merged since), BibTeX keys included
  3. appends the rows to datasets/data.csv (helper columns like doi/flags are dropped)
  4. appends their BibTeX entries to datasets/bibtexs.bib
  5. writes a short report (default merge_report.md) of what changed and what to check

Nothing is written if a check fails. Everything derived from these two files (similarity
matrices, abstract embeddings, co-author and citation matrix) is recomputed afterwards by
update_similarity_matrices_and_author_connections.py (update-matrices.yml after a PR merge).

Usage:
  python git_actions_scripts/merge_studies.py categorised.csv proposed.bib
  python git_actions_scripts/merge_studies.py --selfcheck
"""
import argparse
import os
import re
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import categorise_proposed as categorise  # noqa: E402  (panel kinds, value checks)
import search_candidates as search  # noqa: E402  (corpus DOIs)

DATA_PATH = 'datasets/data.csv'
BIBTEX_PATH = 'datasets/bibtexs.bib'
KINDS = {column: kind for panel in categorise.PANELS.values() for column, kind in panel.items()}
BIB_ENTRY = re.compile(r'@\w+\s*\{\s*(\d+)_[^,]*,.*?\r?\n\}', re.S)


class MergeError(Exception):
    pass


def doi_of(row, entry=''):
    """From the doi column, else the Study Link, else the doi field of the BibTeX entry."""
    field = re.search(r'^\s*doi\s*=\s*\{([^}]*)\}', entry, re.M | re.I)
    for value in (row.get('doi'), row.get('Study Link'), field and field.group(1)):
        found = search.DOI_RE.search(value or '')
        if found:
            return found.group(0).lower()
    return ''


def bib_entries(raw):
    """{study ID: whole entry text}"""
    return {int(m.group(1)): m.group(0) for m in BIB_ENTRY.finditer(raw)}


def check(new, data, bib, corpus):
    """Raises MergeError with every problem found; returns warnings."""
    errors, warnings = [], []
    vocab = categorise.load_vocabulary(data)
    missing = [c for c in data.columns if c not in new.columns]
    if missing:
        raise MergeError(f'columns missing in the input: {missing}')
    ids = pd.to_numeric(new['ID'], errors='coerce')
    if ids.isna().any():
        raise MergeError(f'IDs that are not numbers: {new.loc[ids.isna(), "ID"].tolist()}')
    new['ID'] = ids.astype(int)

    if new['ID'].duplicated().any():
        errors.append(f'IDs twice in the input: {sorted(set(new.loc[new.ID.duplicated(), "ID"]))}')
    known = {doi: sid for sid, (doi, _) in corpus.items() if doi}
    for _, row in new.iterrows():
        sid = row['ID']
        doi = doi_of(row, bib.get(sid, ''))
        if not doi:
            warnings.append(f'ID {sid}: no DOI, so OpenAlex cannot provide its citations; add them by hand')
        elif doi in known:
            errors.append(f'ID {sid}: DOI {doi} is already study {known[doi]}')
        if sid not in bib:
            errors.append(f'ID {sid}: no BibTeX entry with key "{sid}_..." in proposed.bib')
        empty = [c for c in data.columns if not str(row[c]).strip()]
        if empty:
            errors.append(f'ID {sid}: empty columns {empty} (use N/A where nothing applies)')
        for column, kind in KINDS.items():
            if str(row[column]).strip():
                _, flags = categorise.clean_value(column, kind, row[column], vocab)
                warnings += [f'ID {sid}, {categorise.short(column)}: {f}' for f in flags]
    if errors:
        raise MergeError('\n'.join(errors))
    return warnings


def renumbering(provisional, existing):
    """{provisional ID: final ID}, numbered on from the highest ID in data.csv."""
    start = int(pd.to_numeric(existing).max()) + 1
    return {old: start + i for i, old in enumerate(sorted(provisional))}


def rekey(entry, sid):
    """The BibTeX entry with its key prefix '<ID>_' set to sid."""
    return re.sub(r'^(@\w+\s*\{\s*)\d+_', rf'\g<1>{sid}_', entry, count=1)


def merge(categorised_path, bib_path, report_path):
    data = pd.read_csv(DATA_PATH, dtype=str, keep_default_na=False)
    new = pd.read_csv(categorised_path, dtype=str, keep_default_na=False)
    with open(bib_path, encoding='utf-8') as f:
        bib = bib_entries(f.read())
    with open(BIBTEX_PATH, encoding='utf-8', newline='') as f:
        corpus_bib = f.read()
    corpus = {int(sid): value for sid, value in search.load_corpus(BIBTEX_PATH).items()}
    warnings = check(new, data, bib, corpus)
    final = renumbering(new['ID'], data['ID'])
    bib = {final[sid]: rekey(bib[sid], final[sid]) for sid in final}
    new['ID'] = new['ID'].map(final)
    new_ids = sorted(new['ID'])

    merged = pd.concat([data, new[data.columns].astype(str)], ignore_index=True)
    merged = merged.sort_values('ID', key=lambda s: s.astype(int))
    # same line endings as the files already use; pandas writes os.linesep, like git's checkout
    eol = '\r\n' if '\r\n' in corpus_bib else '\n'
    entries = [bib[sid].replace('\r\n', '\n').replace('\n', eol) for sid in new_ids]
    merged.to_csv(DATA_PATH, index=False)
    with open(BIBTEX_PATH, 'w', encoding='utf-8', newline='') as f:
        f.write(corpus_bib.rstrip() + eol + eol + (eol + eol).join(entries) + eol)

    title = new.set_index('ID')['Title']
    lines = [f'# {len(new_ids)} new studies', '']
    lines += [f'- [{sid}] {title[sid]}' for sid in new_ids]
    moved = [f'{old} → {sid}' for old, sid in final.items() if old != sid]
    if moved:
        lines += ['', f'Renumbered after the last study in {DATA_PATH}: {", ".join(moved)}']
    lines += ['', '## Please check', '']
    lines += [f'- {w}' for w in warnings] or ['- nothing']
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print(f'merged {len(new_ids)} studies, {len(warnings)} warnings; report: {report_path}', file=sys.stderr)


def selfcheck():
    raw = '@inproceedings{142_kim_2026,\r\n    title = {X},\r\n}\r\n\r\n@article{143_lee_2025,\n  title = {Y}\n}\n'
    assert sorted(bib_entries(raw)) == [142, 143] and bib_entries(raw)[143].endswith('}')
    assert doi_of({'Study Link': 'https://ieeexplore.ieee.org/x'}, '  doi = {10.1109/JSEN.2026.1},') == \
        '10.1109/jsen.2026.1'

    corpus = {1: ('10.1145/a', '')}
    data = pd.read_csv(DATA_PATH, dtype=str, keep_default_na=False)
    row = data.iloc[[0]].copy()
    row['ID'], row['doi'] = '999', '10.1145/row'
    assert check(row.copy(), data, {999: ''}, corpus) == []  # a real corpus row raises no warning
    last = int(data['ID'].astype(int).max())
    assert renumbering(pd.Series([last + 2, 5]), data['ID']) == {5: last + 1, last + 2: last + 2}
    assert rekey('@article{142_lee_2025,\n  title = {142_x}\n}', 150) == '@article{150_lee_2025,\n  title = {142_x}\n}'
    for change, message in [({'doi': '10.1145/a'}, 'already study'),
                            ({'Gesture': ''}, 'empty columns')]:
        bad = row.copy().assign(**change)
        try:
            check(bad, data, {999: '', int(bad['ID'].iloc[0]): ''}, corpus)
            raise AssertionError(f'no error for {change}')
        except MergeError as e:
            assert message in str(e), e
    assert check(row.assign(Gesture='Nodding Wildly'), data, {999: ''}, corpus) == \
        ['ID 999, Gesture: new value: Nodding Wildly']
    print('self-check ok')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('categorised', nargs='?', help='reviewed categorised.csv')
    parser.add_argument('bibtex', nargs='?', help='proposed.bib from extract_studies.py')
    parser.add_argument('--report', default='merge_report.md')
    parser.add_argument('--selfcheck', action='store_true')
    args = parser.parse_args()
    if args.selfcheck or not args.categorised:
        selfcheck()
        raise SystemExit
    if not args.bibtex:
        parser.error('proposed.bib is missing')
    try:
        merge(args.categorised, args.bibtex, args.report)
    except MergeError as e:
        sys.exit(f'nothing merged:\n{e}')
