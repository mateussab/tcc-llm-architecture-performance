"""Gera graficos para a monografia a partir das tabelas de analise."""
import argparse
import csv
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,default=Path('performance-tests/results/open-load/analysis/controlled'))
    parser.add_argument('--output',type=Path,default=None)
    args=parser.parse_args()
    out=args.output or args.input/'figures'
    out.mkdir(parents=True,exist_ok=True)
    desc=read(args.input/'descriptive-statistics.csv')
    comp=read(args.input/'comparative-statistics.csv')
    plt.rcParams.update({'font.size':10,'axes.spines.top':False,'axes.spines.right':False,'svg.fonttype':'none'})
    archs=[('monolith','Monólito','o','-'),('microservices','Microsserviços','s','--')]
    delays=(100,500,2000)
    def save(fig,name):
        fig.savefig(out/(name+'.png'),dpi=300,bbox_inches='tight',facecolor='white')
        fig.savefig(out/(name+'.svg'),bbox_inches='tight',facecolor='white')
        plt.close(fig)
    def plot(metric,ylabel,name,ideal=False,zero=False):
        fig,axes=plt.subplots(1,3,figsize=(12.4,4.0))
        for d,ax in zip(delays,axes):
            for arch,label,marker,style in archs:
                data=sorted([r for r in desc if r['metric']==metric and r['architecture']==arch and int(r['delay_ms'])==d],key=lambda r:int(r['rate']))
                rates=[int(r['rate']) for r in data]
                avg=[float(r['mean']) for r in data]
                err=[max(0,float(r['ci95_upper'])-float(r['mean'])) for r in data]
                ax.errorbar(rates,avg,yerr=err,label=label,marker=marker,linestyle=style,capsize=3,linewidth=1.6,markersize=4)
            if ideal:
                ax.plot(rates,rates,':',label='Demanda ideal',color='0.45',linewidth=1.2)
            if zero: ax.set_ylim(bottom=0)
            ax.set_title(f'Delay: {d} ms')
            ax.set_xticks(rates)
            ax.tick_params(axis='x',labelrotation=35)
            ax.set_xlabel('Taxa programada (req/s)')
            ax.set_ylabel(ylabel)
            ax.grid(axis='y',alpha=.2)
        handles,labels=axes[0].get_legend_handles_labels()
        fig.legend(handles,labels,loc='upper center',ncol=len(labels),frameon=False)
        fig.text(.5,.005,'Média de cinco execuções; barras: IC t de 95% não ajustado. Escalas variam por painel.',ha='center',fontsize=9)
        fig.tight_layout(rect=(0,.065,1,.88))
        save(fig,name)
    for metric,label,name,ideal,zero in [
        ('latency_avg_ms','Latência média (ms)','01-latencia-media',False,False),
        ('latency_p95_ms','P95 (ms)','02-latencia-p95',False,False),
        ('latency_p99_ms','P99 (ms)','03-latencia-p99',False,False),
        ('valid_rps_nominal','Válidas / 60 s (req/s)','04-demanda-atendida',True,True),
        ('dropped_pct','Iterações descartadas (%)','05-descartes',False,True),
        ('app_cpu_pct','CPU total da aplicação (%)','06-cpu',False,True),
        ('app_memory_mib','Memória total da aplicação (MiB)','07-memoria',False,True)]:
        plot(metric,label,name,ideal,zero)
    # Eixo logaritmico para visualizar overheads pequenos e grandes sem omitir cenarios.
    fig,ax=plt.subplots(figsize=(7.5,4.5))
    for d in delays:
        data=sorted([r for r in comp if r['metric']=='latency_avg_ms' and r['measure']=='relative_difference_pct' and int(r['delay_ms'])==d],key=lambda r:int(r['nominal_concurrency']))
        x=[int(r['nominal_concurrency']) for r in data]
        y=[float(r['mean']) for r in data]
        ax.plot(x,y,marker='o',label=f'{d} ms')
    ax.set_yscale('log')
    ax.set_xticks([10,50,100,150,200])
    ax.set_xlabel('Concorrência nominal (taxa × delay)')
    ax.set_ylabel('Overhead relativo da latência média (%)')
    ax.legend(title='Delay',frameon=False)
    ax.grid(axis='y',which='both',alpha=.2)
    fig.tight_layout()
    save(fig,'08-overhead-relativo')
    print(f'8 figuras PNG + SVG: {out.resolve()}')


if __name__=='__main__':
    main()
