"""Download PVGIS SARAH3 and prepare aligned hourly project inputs."""
import argparse
import csv
import io
from pathlib import Path
import urllib.request
import urllib.parse
import numpy as np
import pandas as pd

LAT, LON = 27.1290, 49.55245
URL = 'https://re.jrc.ec.europa.eu/api/v5_3/seriescalc?' + urllib.parse.urlencode(dict(lat=LAT,lon=LON,startyear=2021,endyear=2023,angle=27,aspect=0,raddatabase='PVGIS-SARAH3',pvcalculation=0,outputformat='csv'))
HOURS = pd.date_range('2021-01-01', '2024-01-01', freq='h', inclusive='left', tz='UTC')
OUT = Path(__file__).resolve().parent

def make_load():
    rng = np.random.default_rng(42)
    local = HOURS.tz_convert('Asia/Riyadh')
    hour = local.hour.to_numpy()
    day = local.dayofyear.to_numpy()
    weekend = (local.dayofweek.to_numpy() == 4) | (local.dayofweek.to_numpy() == 5)
    # Assumed household: breakfast and evening peaks, seasonal cooling and daily variation.
    seasonal = (1 + np.cos(2*np.pi*(day-205)/365.25))/2
    morning = .48*np.exp(-.5*((hour-7)/1.8)**2)
    evening = 1.12*np.exp(-.5*((hour-20)/2.8)**2)
    cooling = seasonal*(.30 + .93*np.exp(-.5*((hour-15)/4.3)**2))
    date_codes, unique_dates = pd.factorize(local.date)
    daily = rng.normal(0,.15,len(unique_dates))[date_codes]
    load = np.clip(.85+morning+evening+cooling+weekend*.10*np.exp(-.5*((hour-12)/4)**2)+daily+rng.normal(0,.12,len(HOURS)),.8,3.5)
    df = pd.DataFrame({'timestamp_utc': HOURS.strftime('%Y-%m-%dT%H:%M:%SZ'), 'timestamp_saudi': local.strftime('%Y-%m-%dT%H:%M:%S+03:00'), 'load_kw': np.round(load,3), 'data_type':'synthetic_residential'})
    df.to_csv(OUT/'Load_Demand.csv',index=False)
    return df

def parse_weather(raw, save=True):
    lines=raw.splitlines()
    start=next(i for i,l in enumerate(lines) if l.strip().startswith('time,'))
    rows=[]
    for r in csv.DictReader(lines[start:]):
        if not r.get('time') or not __import__('re').fullmatch(r'\d{8}:\d{4}',r['time']): break
        rows.append(r)
    df=pd.DataFrame(rows)
    if 'G(i)' not in df or 'T2m' not in df: raise ValueError(f'Unexpected weather columns: {list(df.columns)}')
    sample=pd.to_datetime(df['time'],format='%Y%m%d:%H%M',utc=True)
    hour=sample.dt.floor('h')
    if len(hour)!=len(HOURS) or hour.duplicated().any() or not pd.DatetimeIndex(hour).equals(HOURS): raise ValueError('PVGIS coverage is not exactly 26,280 consecutive UTC hours.')
    irradiance=pd.to_numeric(df['G(i)'],errors='raise'); temp=pd.to_numeric(df['T2m'],errors='raise')
    if not np.isfinite(irradiance).all() or not np.isfinite(temp).all() or (irradiance<0).any() or (temp<-60).any() or (temp>65).any(): raise ValueError('Invalid or missing weather observations.')
    out=pd.DataFrame({'timestamp_utc':hour.dt.strftime('%Y-%m-%dT%H:%M:%SZ'),'timestamp_saudi':hour.dt.tz_convert('Asia/Riyadh').dt.strftime('%Y-%m-%dT%H:%M:%S+03:00'),'pvgis_sample_time_utc':sample.dt.strftime('%Y-%m-%dT%H:%M:%SZ'),'poa_irradiance_w_m2':irradiance,'ambient_temperature_c':temp,'source':'PVGIS-SARAH3'})
    if save: out.to_csv(OUT/'Weather_Data.csv',index=False)
    return out

def main():
    p=argparse.ArgumentParser(); p.add_argument('--raw',type=Path,help='Optional downloaded PVGIS CSV file'); p.add_argument('--load-only',action='store_true'); a=p.parse_args()
    load=make_load()
    print(f'Load_Demand.csv: {len(load)} rows, {load.load_kw.min():.3f}–{load.load_kw.max():.3f} kW')
    if a.load_only: return
    if a.raw: raw=a.raw.read_text(encoding='utf-8-sig')
    else:
        req=urllib.request.Request(URL,headers={'User-Agent':'EnergyFlowAcademicProject/1.0'})
        with urllib.request.urlopen(req,timeout=120) as r: raw=r.read().decode('utf-8-sig')
    (OUT/'PVGIS_Raw.csv').write_text(raw,encoding='utf-8')
    weather=parse_weather(raw)
    merged=weather.merge(load.drop(columns='timestamp_saudi'),on='timestamp_utc',validate='one_to_one')
    assert len(merged)==26280
    merged.to_csv(OUT/'Energy_Input_Data.csv',index=False)
    print(f'Weather_Data.csv and Energy_Input_Data.csv: {len(merged)} rows each')

if __name__=='__main__': main()
