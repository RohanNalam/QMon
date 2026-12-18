"""Reproducible report figures. All coordinates are calculated from report data."""
import datetime as dt
import os
from pathlib import Path

os.environ.setdefault('MPLCONFIGDIR', str(Path('cache/matplotlib').resolve()))
import matplotlib
matplotlib.use('Agg')
import matplotlib.dates as mdates
import matplotlib.ticker as mtick
import matplotlib.pyplot as plt
import numpy as np

from baselines import MODELS

INK = '#163048'
TEAL = '#007C78'
GOLD = '#C45C1B'
BLUE = '#4763B0'
MUTED = '#52687D'
COLORS = [INK, GOLD, BLUE, TEAL]
plt.rcParams.update({'font.family':'DejaVu Sans', 'font.size':10, 'text.color':INK,
                     'axes.labelcolor':INK, 'axes.titlecolor':INK, 'axes.titleweight':'bold',
                     'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False,
                     'axes.edgecolor':'#D1DBE3','xtick.color':MUTED,'ytick.color':MUTED,
                     'ytick.major.size':0, 'axes.titlepad':12, 'xtick.major.size':3})


def frame(title, caption):
    fig, axes = plt.subplots(1,2,figsize=(12,4.8))
    fig.subplots_adjust(left=.075,right=.965,bottom=.19,top=.72,wspace=.29)
    fig.text(.035,.9,title,fontsize=18,weight='bold')
    fig.text(.035,.83,caption,color=MUTED,fontsize=10.5)
    for ax in axes:
        ax.set_axisbelow(True)
        ax.grid(axis='y', color='#E0E9EF', lw=.8)
    return fig, axes


def finish(fig, filename, note):
    fig.text(.035,.04,note,fontsize=9,color=MUTED)
    fig.savefig(filename,dpi=175,facecolor='white')
    plt.close(fig)


def training(stats, daily, out):
    fig,(a,b) = frame('Price coverage and stability',
                       'Training sample   /   February 2024 through December 2025   /   English collectible printings')
    x = [dt.date.fromisoformat(row['day']) for row in daily]
    y = [row['positive_market'] for row in daily]
    a.set_title('Printings with positive market prices',loc='left')
    a.fill_between(x,y,alpha=.09,color=TEAL)
    a.plot(x,y,color=TEAL,lw=1.6)
    a.set_ylim(0,max(y)*1.1)
    a.set_xlim(x[0],x[-1])
    a.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[3,9]))
    a.xaxis.set_major_formatter(mdates.DateFormatter('%b %Y'))
    a.yaxis.set_major_formatter(mtick.StrMethodFormatter('{x:,.0f}'))
    b.set_title('Share of prices unchanged across each gap',loc='left')
    b.set_ylim(0,1)
    b.yaxis.set_major_formatter(mtick.PercentFormatter(1,0))
    bars=b.bar([str(row['days'])+'d' for row in stats['horizons']],
               [row['flat'] for row in stats['horizons']],width=.65,
               color=[INK,INK,TEAL,INK,INK])
    b.bar_label(bars,labels=[f'{bar.get_height():.1%}' for bar in bars],padding=5)
    finish(fig,out/'coverage.png','Each comparison requires positive prices on both calendar dates. Equal endpoints can mask a change between them.')


def validation(metrics, daily, out):
    fig,(a,b) = frame('Forecast error by horizon',
                       'Walk-forward validation   /   January through June 2026   /   Lower error is better')
    a.set_title('Mean absolute log-return error',loc='left')
    b.set_title('Seven-day error by forecast date',loc='left')
    for name, color in zip(MODELS, COLORS):
        rows = [r for r in metrics if r['model']==name]
        a.plot([str(r['horizon'])+'d' for r in rows],[100*r['log_mae'] for r in rows],
               marker='o',ms=5,lw=2,label=name,color=color)
        y = np.array([100*r[name] for r in daily if r['horizon']==7])
        x = [dt.date.fromisoformat(r['origin']) for r in daily if r['horizon']==7]
        b.plot(x[6:],np.convolve(y,np.ones(7)/7,mode='valid'),lw=1.5,color=color)
    for axis in (a,b):
        axis.set_ylim(bottom=0)
    a.set_ylabel('Absolute log error × 100')
    a.legend(frameon=False,fontsize=9,ncol=2,loc='upper left')
    b.xaxis.set_major_locator(mdates.MonthLocator())
    b.xaxis.set_major_formatter(mdates.DateFormatter('%b'))
    b.set_xlim(x[0],x[-1])
    finish(fig,out/'forecast_errors.png','Daily means give each origin equal weight. Both charts use log error × 100. The right panel shows trailing seven-origin averages.')
