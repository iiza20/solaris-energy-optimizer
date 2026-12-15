"""Hourly AC-bus simulation. Forecasts use only previous-day-or-earlier observations."""
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import linprog
from sklearn.ensemble import HistGradientBoostingRegressor
from prepare_inputs import HOURS, URL, parse_weather
ROOT=Path(__file__).parent

def load_weather(raw=None, demo=False):
    if demo:
        t=HOURS.tz_convert('Asia/Riyadh'); h=t.hour.to_numpy(); d=t.dayofyear.to_numpy(); rng=np.random.default_rng(42)
        season=np.cos(2*np.pi*(d-172)/365.25); length=12+1.6*season
        sun=np.maximum(0,np.sin(np.pi*(h-(12-length/2))/length)); cloud=np.clip(rng.normal(.82,.13,len(h)),.25,1)
        g=1000*sun*cloud*(.93+.07*season); temp=28+10*season+5*np.cos(2*np.pi*(h-15)/24)+rng.normal(0,1.3,len(h))
        return pd.DataFrame({'timestamp_utc':HOURS,'poa_irradiance_w_m2':g,'ambient_temperature_c':temp,'source':'SYNTHETIC DEMO — NOT PVGIS'})
    if raw is not None: w=parse_weather(raw, save=False)
    elif (ROOT/'Weather_Data.csv').exists(): w=pd.read_csv(ROOT/'Weather_Data.csv')
    else:
        import urllib.request
        with urllib.request.urlopen(URL,timeout=45) as r: raw=r.read().decode('utf-8-sig')
        w=parse_weather(raw)
        (ROOT/'PVGIS_Raw.csv').write_text(raw,encoding='utf-8')
    if not w['source'].eq('PVGIS-SARAH3').all(): raise ValueError('Unexpected weather source')
    w['timestamp_utc']=pd.to_datetime(w.timestamp_utc,utc=True)
    if not pd.DatetimeIndex(w.timestamp_utc).equals(HOURS): raise ValueError('Incorrect weather timeline')
    return w

def make_inputs(w,pv=5,inv=.96,noct=45,gamma=-.0035):
    l=pd.read_csv(ROOT/'Load_Demand.csv'); l['timestamp_utc']=pd.to_datetime(l.timestamp_utc,utc=True)
    d=w.merge(l[['timestamp_utc','load_kw']],on='timestamp_utc',validate='one_to_one').sort_values('timestamp_utc').reset_index(drop=True)
    if len(d)!=26280 or not pd.DatetimeIndex(d.timestamp_utc).equals(HOURS): raise ValueError('Incomplete data')
    g=d.poa_irradiance_w_m2.to_numpy(); t=d.ambient_temperature_c.to_numpy(); tc=t+(noct-20)/800*g
    d['cell_temperature_c']=tc; d['pv_kw']=np.clip(pv*g/1000*(1+gamma*(tc-25)),0,pv)*inv
    return d

def predict(d):
    t=d.timestamp_utc.dt.tz_convert('Asia/Riyadh'); h=t.dt.hour; day=t.dt.dayofyear
    x=pd.DataFrame({'sin_h':np.sin(2*np.pi*h/24),'cos_h':np.cos(2*np.pi*h/24),'sin_d':np.sin(2*np.pi*day/365.25),'cos_d':np.cos(2*np.pi*day/365.25),'weekend':t.dt.dayofweek.isin([4,5]).astype(int)})
    # 24 h UTC-day horizon: lag 24 is known for every forecast hour at day start.
    for col in ['pv_kw','load_kw','ambient_temperature_c','poa_irradiance_w_m2']:
        for lag in (24,48,168): x[f'{col}_{lag}']=d[col].shift(lag)
    train=d.timestamp_utc.dt.year.lt(2023)&x.notna().all(axis=1); test=d.timestamp_utc.dt.year.eq(2023)
    out=d.loc[test].copy().reset_index(drop=True); metrics={}
    for col in ['pv_kw','load_kw']:
        model=HistGradientBoostingRegressor(max_iter=100,max_leaf_nodes=24,l2_regularization=1,random_state=42)
        model.fit(x.loc[train],d.loc[train,col]); pred=np.clip(model.predict(x.loc[test]),0,float(d.loc[train,col].max()))
        if col=='pv_kw':
            # Set night predictions to zero only where historical same-hour solar is consistently zero.
            night=d[col].shift(24).eq(0)&d[col].shift(48).eq(0)&d[col].shift(168).eq(0)
            pred[night.loc[test].to_numpy()]=0
        out['forecast_'+col]=pred; y=out[col].to_numpy(); err=pred-y; denom=np.sum((y-y.mean())**2)
        metrics[col]={'MAE (kW)':float(np.abs(err).mean()),'RMSE (kW)':float(np.sqrt(np.mean(err**2))),'R²':float(1-np.sum(err**2)/denom) if denom else np.nan}
    return out,metrics

def plan(pv,load,buy,sell,e,cap,pmax,eta=.95):
    n=len(pv); surplus=np.maximum(pv-load,0); deficit=np.maximum(load-pv,0)
    # charge, discharge, end-of-hour stored energy; no grid charging, no battery export.
    obj=np.r_[sell+1e-6,-buy+1e-6,np.zeros(n)]; obj[-1]=-min(float(np.mean(buy)),float(np.max(buy)))*eta
    A=np.zeros((n,3*n)); b=np.zeros(n); b[0]=e
    for i in range(n):
        A[i,i]=-eta; A[i,n+i]=1/eta; A[i,2*n+i]=1
        if i: A[i,2*n+i-1]=-1
    bounds=[(0,min(pmax,v)) for v in surplus]+[(0,min(pmax,v)) for v in deficit]+[(.2*cap,.9*cap)]*n
    r=linprog(obj,A_eq=A,b_eq=b,bounds=bounds,method='highs')
    if not r.success: raise RuntimeError(r.message)
    return r.x[:n],r.x[n:2*n]

def simulate(d,cap=10,pmax=5,buy=.18,sell=.07,tou=False,peak=.35,offpeak=.12,smart=False,eta=.95):
    if min(buy,sell,peak,offpeak)<0 or cap<=0 or pmax<=0: raise ValueError('Invalid parameters')
    pv=d.pv_kw.to_numpy(); load=d.load_kw.to_numpy(); h=d.timestamp_utc.dt.tz_convert('Asia/Riyadh').dt.hour.to_numpy()
    prices=np.where((h>=17)&(h<22),peak,offpeak) if tou else np.full(len(d),buy)
    sale=np.full(len(d),sell); e=.5*cap; rows=[]
    for start in range(0,len(d),24):
        end=min(start+24,len(d)); sl=slice(start,end)
        if smart: pc,pd_=plan(d.forecast_pv_kw.to_numpy()[sl],d.forecast_load_kw.to_numpy()[sl],prices[sl],sale[sl],e,cap,pmax,eta)
        for i in range(start,end):
            s=max(0,pv[i]-load[i]); f=max(0,load[i]-pv[i]); k=i-start
            # Real-time safety correction: use actual power and current stored energy.
            c=min(s,pmax,max(0,(.9*cap-e)/eta))
            dis=min(f,pmax,max(0,(e-.2*cap)*eta))
            if smart: c=min(c,max(0,pc[k])); dis=min(dis,max(0,pd_[k]))
            e+=eta*c-dis/eta; imp=f-dis; exp=s-c
            rows.append((c,dis,e,100*e/cap,imp,exp,imp*prices[i]-exp*sale[i],prices[i],sale[i],pv[i]+imp+dis-load[i]-c-exp))
    a=pd.DataFrame(rows,columns=['charge_kw','discharge_kw','stored_kwh','soc_pct','import_kw','export_kw','cost_sar','buy_sar_kwh','sell_sar_kwh','balance_residual_kw'])
    o=pd.concat([d.reset_index(drop=True),a],axis=1); o['decision']=np.select([o.charge_kw>1e-7,o.discharge_kw>1e-7,o.import_kw>1e-7,o.export_kw>1e-7],['Charge from solar','Discharge to load','Import from grid','Export surplus'],default='Solar supports load / idle')
    assert o.balance_residual_kw.abs().max()<1e-7 and o.soc_pct.min()>=20-1e-7 and o.soc_pct.max()<=90+1e-7
    return o

def summary(o,cap):
    end=float(o.stored_kwh.iloc[-1]); cost=float(o.cost_sar.sum()); value=float(o.buy_sar_kwh.mean())*.95
    return {'PV (kWh)':o.pv_kw.sum(),'Load (kWh)':o.load_kw.sum(),'Import (kWh)':o.import_kw.sum(),'Export (kWh)':o.export_kw.sum(),'Charge (kWh)':o.charge_kw.sum(),'Discharge (kWh)':o.discharge_kw.sum(),'Net cost (SAR)':cost,'Inventory-adjusted cost (SAR)':cost-(end-.5*cap)*value,'Final SoC (%)':o.soc_pct.iloc[-1],'Max balance residual (kW)':o.balance_residual_kw.abs().max()}
