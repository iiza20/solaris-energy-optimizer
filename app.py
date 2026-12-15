import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from engine import load_weather,make_inputs,predict,simulate,summary
from prepare_inputs import URL
st.set_page_config(page_title='SOLARIS | AI Energy Flow',page_icon='☀️',layout='wide')
st.markdown('''<style>.block-container{padding-top:2rem;max-width:1450px} [data-testid="stMetric"]{border:1px solid #d5dce1;border-radius:14px;padding:15px} h1{letter-spacing:-.04em} .stCaption{opacity:.9}</style>''',unsafe_allow_html=True)
st.title('SOLARIS  /  AI Energy Flow Optimizer')
st.caption('GREEN ENERGY LAB · IAU JUBAIL · 27.1290° N / 49.55245° E · Residential PV + battery + grid')
with st.sidebar:
    st.header('System configuration')
    source=st.radio('Weather source',['PVGIS-SARAH3 | Historical weather','Synthetic weather | Demonstration'])
    uploaded=st.file_uploader('PVGIS hourly CSV (optional)',type=['csv'])
    st.link_button('Download original PVGIS CSV',URL+'&browser=1')
    pv=st.number_input('PV rated capacity (kW DC)',.5,50.,5.,.5)
    cap=st.number_input('Battery capacity (kWh)',1.,100.,10.,1.)
    pmax=st.number_input('Charge/discharge power (kW AC)',.5,50.,5.,.5)
    st.caption('Inverter 96% · charge/discharge 95% each · SoC 20–90% · initial 50%')
    tou=st.toggle('Time-of-use tariff (hypothetical)',False)
    buy=st.number_input('Import (SAR/kWh)',0.,5.,.18,.01)
    sell=st.number_input('Export (SAR/kWh)',0.,5.,.07,.01)
    peak=st.number_input('Peak 17:00–22:00 Saudi time',0.,5.,.35,.01,disabled=not tou)
    offpeak=st.number_input('Off-peak tariff',0.,5.,.12,.01,disabled=not tou)
    st.caption('Energy charges only; excludes VAT, fixed fees and consumption tiers. Solar-only battery charging.')
    run=st.button('Run simulation',type='primary',use_container_width=True)
@st.cache_data(show_spinner=False)
def data(raw,demo,pv):
    w=load_weather(raw,demo); d=make_inputs(w,pv); test,m=predict(d); return w,test,m
@st.cache_data(show_spinner=False)
def results(test,cap,pmax,buy,sell,tou,peak,offpeak):
    return tuple(simulate(test,cap,pmax,buy,sell,tou,peak,offpeak,smart=s) for s in [False,True])
if run:
    st.session_state.pop('result',None)
    try:
        with st.spinner('Running annual simulation…'):
            demo=source.startswith('Synthetic'); w,test,m=data(uploaded.getvalue().decode('utf-8-sig') if uploaded and not demo else None,demo,pv)
            base,smart=results(test,cap,pmax,buy,sell,tou,peak,offpeak)
            st.session_state['result']=(w,test,m,base,smart,cap,demo,tou)
    except Exception as e: st.error(f'Simulation unavailable: {e}. Check the data source or upload the PVGIS CSV.')
if 'result' not in st.session_state:
    st.info('Select a weather source, configure the system and run the simulation.')
    st.stop()
w,test,m,base,smart,used_cap,demo,used_tou=st.session_state['result']
if demo: st.caption('Demonstration dataset: synthetic weather and residential demand.')
else: st.caption('PVGIS-SARAH3 historical weather estimates | Synthetic residential demand | 26,280 hourly records (UTC).')
st.caption('Training: 2021–2022 | Test: 2023 | Results reflect the last simulation run.')
b,s=summary(base,used_cap),summary(smart,used_cap); delta=b['Net cost (SAR)']-s['Net cost (SAR)']; ratio=100*delta/b['Net cost (SAR)'] if b['Net cost (SAR)']>0 else None
cols=st.columns(4)
cols[0].metric('PV energy',f"{s['PV (kWh)']:,.0f} kWh")
cols[1].metric('AI grid cost',f"{s['Net cost (SAR)']:,.2f} SAR")
cols[2].metric('Net savings',f'{delta:,.2f} SAR',f'{ratio:.2f}%' if ratio is not None else None,delta_color='normal')
cols[3].metric('Energy balance error',f"{s['Max balance residual (kW)']:.1e} kW")
flow,annual,ml,method=st.tabs(['Hourly energy flow','Annual comparison','AI forecast accuracy','Methodology & exports'])
with flow:
    day=st.date_input('UTC day',value=pd.Timestamp('2023-07-15').date(),min_value=pd.Timestamp('2023-01-01').date(),max_value=pd.Timestamp('2023-12-31').date())
    h=st.slider('Hour (UTC; Saudi time = UTC + 3)',0,23,12); idx=(pd.Timestamp(day,tz='UTC')-pd.Timestamp('2023-01-01',tz='UTC')).days*24+h; r=smart.iloc[idx]
    st.subheader(str(r.timestamp_utc.tz_convert('Asia/Riyadh'))+'  |  '+r.decision)
    labels=['Solar PV','Grid','Battery','Home load','Grid export','Battery storage']; src=[0,0,0,1,2]; dst=[3,5,4,3,3]; val=[min(r.pv_kw,r.load_kw),r.charge_kw,r.export_kw,r.import_kw,r.discharge_kw]
    fig=go.Figure(go.Sankey(node=dict(label=labels,pad=24,thickness=22,color=['#e6aa37','#7185a6','#24a78c','#344c70','#7185a6','#24a78c']),link=dict(source=src,target=dst,value=val)))
    fig.update_layout(height=310,margin=dict(l=10,r=10,t=10,b=10),font=dict(color='#243b53'),paper_bgcolor='#f6f8fb'); st.plotly_chart(fig,use_container_width=True)
    c=st.columns(4); c[0].metric('PV AC',f'{r.pv_kw:.2f} kW'); c[1].metric('Demand',f'{r.load_kw:.2f} kW'); c[2].metric('Battery SoC',f'{r.soc_pct:.1f}%'); c[3].metric('Grid net import',f'{r.import_kw-r.export_kw:.2f} kW')
    st.write('Day-ahead dispatch accounts for expected demand, PV output and tariffs. Hourly operation respects battery limits and balances residual demand or surplus with the grid.')
    chunk=smart.iloc[idx-h:idx-h+24]; st.plotly_chart(px.line(chunk,x='timestamp_utc',y=['pv_kw','load_kw','charge_kw','discharge_kw','import_kw','export_kw'],labels={'value':'Power (kW)','timestamp_utc':'UTC'}),use_container_width=True)
    st.plotly_chart(px.line(chunk,x='timestamp_utc',y='soc_pct',range_y=[0,100],labels={'soc_pct':'SoC (%)'}),use_container_width=True)
with annual:
    st.dataframe(pd.DataFrame({'Rule-based':b,'AI + optimization':s}).style.format('{:,.3f}'),use_container_width=True)
    st.caption('Inventory-adjusted cost values the change in stored energy at the mean import tariff × discharge efficiency. This is a comparison metric, not a utility bill.')
    monthly=[]
    for name,o in [('Rule-based',base),('AI + optimization',smart)]:
        a=o.assign(month=o.timestamp_utc.dt.strftime('%Y-%m')).groupby('month',as_index=False)[['cost_sar','import_kw','export_kw']].sum(); a['strategy']=name; monthly.append(a)
    st.plotly_chart(px.bar(pd.concat(monthly),x='month',y='cost_sar',color='strategy',barmode='group',labels={'cost_sar':'Net energy cost (SAR)'}),use_container_width=True)
    st.plotly_chart(px.line(smart.iloc[::6],x='timestamp_utc',y='soc_pct',labels={'soc_pct':'SoC (%)'}),use_container_width=True)
with ml:
    st.dataframe(pd.DataFrame(m).T.style.format('{:.4f}'),use_container_width=True)
    st.caption('Histogram Gradient Boosting | Calendar features and 24, 48, 168 h lags | Day-ahead forecasting using prior observations. Targets: modeled PV output and synthetic demand.')
    t=test.iloc[:168]; st.plotly_chart(px.line(t,x='timestamp_utc',y=['pv_kw','forecast_pv_kw','load_kw','forecast_load_kw'],labels={'value':'Power (kW)'}),use_container_width=True)
with method:
    scenario = 'TOU' if used_tou else 'Flat'
    st.markdown('''**Model:** fixed south-facing 27° PV; NOCT 45°C; γ = −0.0035/°C; DC output capped at nameplate, then 96% inverter. Battery is modeled at the AC bus with 95% charge and discharge efficiencies. 1 h step; 20–90% SoC; start 50%.\n\n**Control:** greedy self-consumption baseline vs gradient boosting + 24-hour linear programming (SciPy HiGHS). Forecast plan is corrected in real time; no simultaneous charging/discharging or import/export. No grid charging or battery export. Terminal value discourages artificial emptying at daily planning boundaries; annual final inventory is disclosed.\n\n**Limits:** simulated household demand; historical irradiance estimates rather than measured rooftop output; no degradation, inverter clipping beyond the chosen cap, capital costs, or network charges. Flat and hypothetical time-of-use tariffs are evaluated separately. ''')
    st.download_button('Weather data CSV',w.to_csv(index=False),'Weather_DEMO.csv' if demo else 'Weather_Data.csv','text/csv')
    st.download_button('Traditional results CSV',base.to_csv(index=False),f'Traditional_DEMO_{scenario}.csv' if demo else f'Traditional_2023_{scenario}.csv','text/csv')
    st.download_button('AI results CSV',smart.to_csv(index=False),f'AI_DEMO_{scenario}.csv' if demo else f'AI_2023_{scenario}.csv','text/csv')
    st.download_button('Summary comparison CSV',pd.DataFrame({'Rule-based':b,'AI + optimization':s}).to_csv(),f'Comparison_DEMO_{scenario}.csv' if demo else f'Comparison_2023_{scenario}.csv','text/csv')
