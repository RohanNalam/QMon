"""Plot stored, verified scores without retraining or selecting models."""
from pathlib import Path
import os, csv, json
import datetime as dt
import numpy as np
os.environ.setdefault('MPLCONFIGDIR',str(Path('cache/matplotlib').resolve()))
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt, dates as mdates
from matplotlib.ticker import PercentFormatter

root=Path('data/final')
folder=Path('output/figures')
navy='#17364b'
teal='#007775'
gold='#b34a22'
gray='#596d7c'
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':9,'axes.spines.top':False,
                     'axes.spines.right':False,'axes.spines.left':False,'axes.spines.bottom':False,
                     'axes.labelcolor':navy,'axes.titlecolor':navy,'xtick.color':gray,'ytick.color':gray,
                     'xtick.major.size':0,'ytick.major.size':0,'text.color':navy})


def read(name):
    with (root/name).open(encoding='utf8') as f:
        return list(csv.DictReader(f))


def panel(size):
    fig,ax=plt.subplots(figsize=size,layout='constrained')
    ax.set_axisbelow(True)
    ax.grid(axis='y',color='#dae2e5',lw=.65)
    return fig,ax


def finish(fig,name):
    for ext in ['png','svg','pdf']:
        fig.savefig(folder/f'{name}.{ext}',dpi=320,facecolor='white')
    plt.close(fig)


def charts():
    if not json.loads((root/'verification.json').read_bytes())['all_daily_losses_reproduced']:
        raise ValueError('Verification required')
    folder.mkdir(parents=True,exist_ok=True)
    rows=read('results.csv')
    fig,ax=panel((7,2.35))
    for k,style,label,color in [('Persistence','--o','Unchanged price',navy),('RHM','-s','Rarity Hybrid Model',teal),
                                ('LightGBM',':^','LightGBM',gold)]:
        a=[r for r in rows if r['model']==k]
        ax.plot([r['horizon']+'d' for r in a],[100*float(r['log_mae']) for r in a],style,color=color,lw=1.6,ms=4,label=label)
    ax.set_ylabel('Mean absolute log error × 100')
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False,fontsize=8.5,loc='upper left')
    finish(fig,'horizon')
    rows=read('paired_7d.csv')
    fig,ax=panel((7,2.22))
    key=[('RHM','RHM_no_graph','Without graph'),('RHM','RHM_no_events','Without events'),
         ('RHM','RHM_no_spread','Without propagation'),('RHM','RHM_price','Prices only')]
    ax.axvline(0,color=navy,lw=1,ls='--')
    for i,(name,ref,desc) in enumerate(key):
        r=next(x for x in rows if x['model']==name and x['reference']==ref)
        a,b,d=[10000*float(r[k]) for k in ('lower14','upper14','delta')]
        ax.plot([a,b],[i,i],color=teal,lw=2)
        ax.plot(d,i,'o',color=navy,ms=6)
    ax.set_yticks(range(len(key)),labels=[k[2] for k in key])
    ax.set_xlabel('Full model minus reduced model, log MAE × 10,000')
    ax.set_ylim(3.45,-.45)
    finish(fig,'contrasts')
    rows=[r for r in read('daily.csv') if r['horizon']=='7']
    fig,ax=panel((7,2.28))
    days=[dt.date.fromisoformat(r['origin']) for r in rows]
    values=np.array([float(r['RHM'])-float(r['RHM_no_graph']) for r in rows])*1e4
    ax.bar(days,values,color=[teal if x<0 else gold for x in values],width=.9)
    ax.axhline(0,color=navy,lw=.8)
    ax.set_ylabel('Difference × 10,000')
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%b'))
    ax.set_xlim(days[0]-dt.timedelta(days=2),days[-1]+dt.timedelta(days=2))
    finish(fig,'daily')


if __name__=='__main__':
    charts()
