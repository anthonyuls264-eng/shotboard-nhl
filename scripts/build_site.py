#!/usr/bin/env python3
"""Build a self-contained static site artifact from a verified snapshot."""
from __future__ import annotations
import json
from pathlib import Path
import shutil
import sys

BASE=Path(__file__).resolve().parents[1]
WEB=BASE/'web'
DATA=BASE/'data'
DIST=BASE/'dist'

def main():
    source=DATA/'index.json'
    if not source.exists():
        raise SystemExit('Cannot publish: no verified data/index.json.')
    snap=json.loads(source.read_text())
    if not snap.get('players'):
        raise SystemExit('Cannot publish: snapshot is empty.')
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    for path in WEB.glob('*'):
        if path.is_file(): shutil.copy2(path,DIST/path.name)
    (DIST/'data'/'players').mkdir(parents=True)
    (DIST/'.nojekyll').write_text('', encoding='utf-8')
    for path in [DATA/'index.json',DATA/'health.json']:
        if path.exists(): shutil.copy2(path,DIST/'data'/path.name)
    details=0
    for p in snap['players']:
        src=DATA/'players'/f"{p['id']}.json"
        if src.exists():
            shutil.copy2(src,DIST/'data'/'players'/src.name)
            details+=1
    if details != len(snap['players']):
        raise SystemExit(f'Incomplete static site: {details} player pages for {len(snap["players"])} players.')
    print(f'Built {DIST} with {details} player pages; source timestamp {snap["generatedAt"]}')

if __name__=='__main__':main()
