"""Seal the study design and export only data visible before July 2026."""
import datetime as dt
import json
import os
import numpy as np
from pathlib import Path
from panel import DB, OUT, VALIDATION, TEST, HORIZONS, START, END, load, validate_audit, Panel
from download import digest, utc

ROOT=Path('data/research')
SEAL=Path('study.lock.json')
DEV=ROOT/'development.npz'


def policy():
    audit=json.loads(DB.with_suffix('.audit.json').read_bytes())
    validate_audit(audit)
    run=json.loads((OUT/'run.json').read_bytes())
    if run['dataset']!=audit['dataset_sha256'] or run['cohort']!=audit['policy_sha256']:
        raise RuntimeError('Baseline fingerprints do not match audit')
    return dict(dataset=run['dataset'],cohort=run['cohort'],baseline=digest((OUT/'run.json').read_bytes()),
                train=[str(START),str(VALIDATION-dt.timedelta(days=1))],
                validation=[str(VALIDATION),str(TEST-dt.timedelta(days=1))],
                holdout=[str(TEST),str(END)],horizons=list(HORIZONS),primary_horizon=7,
                primary_loss='equal-date mean absolute log return error',
                evaluation='daily rolling origin, monthly refit, outcomes strictly before fit date',
                primary_contrast='RHM versus RHM without network on matched pairs',
                restrictions='No test scoring until final model, ablations, calibration and economics are frozen. No test tuning.',
                sentiment='Only features available by origin. Keep prospective sentiment separate from retrospective comparisons.')


def verify_seal():
    record=json.loads(SEAL.read_bytes())
    if record['design']!=policy() or record['design']['holdout']!=['2026-07-01','2026-12-16']:
        raise RuntimeError('Study lock mismatch')
    for name,sha in record['guards'].items():
        if digest(Path(name).read_bytes())!=sha:
            raise RuntimeError('Changed locked code: '+name)
    return record


def development():
    verify_seal()
    if digest(DEV.read_bytes())!=DEV.with_suffix('.sha256').read_text().strip():
        raise RuntimeError('Development cache changed')
    with np.load(DEV,allow_pickle=False) as data:
        p=Panel(data['dates'].tolist(),data['product'],data['printing'],data['rarity'],
                data['group'],data['prices'],data['quotes'])
    expected=[str(START+dt.timedelta(days=i)) for i in range((TEST-START).days)]
    if p.dates!=expected or len(p.prices)!=len(expected):
        raise RuntimeError('Development period is outside the lock')
    return p


def seal():
    ROOT.mkdir(parents=True,exist_ok=True)
    if not SEAL.exists():
        guards={k:digest(Path(k).read_bytes()) for k in ('panel.py','cohort.json','baselines.py','score.py','study_lock.py')}
        with SEAL.open('x',encoding='utf8') as f:
            json.dump(dict(sealed_utc=utc(),design=policy(),guards=guards),f,indent=2)
    print(verify_seal(),flush=True)
    if not DEV.exists():
        p,_=load()
        tmp=DEV.with_suffix('.tmp.npz')
        np.savez(tmp,**p.__dict__)
        DEV.with_suffix('.sha256').write_text(digest(tmp.read_bytes()))
        tmp.replace(DEV)
    p=development()
    print('Isolated',p.dates[0],p.dates[-1],p.prices.shape,flush=True)


if __name__=='__main__':
    seal()
