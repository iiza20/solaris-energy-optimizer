# SOLARIS — AI-Based Energy Flow Optimizer
Green Energy Laboratory | IAU Jubail

## Local operation
Python 3.10–3.12 and internet access are required. Open a terminal in this directory:

```sh
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open http://localhost:8501, select PVGIS-SARAH3 and run the simulation.

## Cloudflare deployment
Requires a Cloudflare Workers Paid account, a current Node.js version and Docker Desktop (running in Linux containers mode on Windows). This package uses Cloudflare Containers to retain the Python runtime.

For reproducible results, copy `Weather_Data.csv` from the directory of the previously completed PVGIS run into this directory before deployment. If unavailable, the application retrieves PVGIS data at runtime, or accepts the original hourly CSV through its upload control. Keep `Load_Demand.csv` unchanged.

```sh
npm install
npx wrangler login
npx wrangler deploy
```

Open the workers.dev address printed by Wrangler once the container is provisioned. Run both tariff scenarios and check their output against the local run. Cloudflare Containers incur usage charges; monitor the account's usage.

## Model and data
- PVGIS 5.3 SARAH3, 27.1290 N, 49.55245 E; hourly 2021–2023 UTC, south-facing 27° plane. [PVGIS documentation](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis/using-pvgis-5/pvgis-5-user-manual_en).
- Residential load: 26,280 synthetic hourly observations; not metered demand. PV output is physically modeled from historical irradiance and temperature estimates.
- PV: 5 kW DC; inverter 96%; NOCT 45°C; temperature coefficient −0.0035/°C. Battery: 10 kWh, 5 kW power limit, 95% charge and discharge efficiencies, initial SoC 50%, limits 20–90%.
- Training period: 2021–2022; independent chronological test: 2023. Histogram Gradient Boosting with calendar features and historical lags; 24-hour linear optimization and hourly constraint correction; greedy self-consumption baseline.
- Default tariffs: 0.18 SAR/kWh import and 0.07 SAR/kWh export. Hypothetical time-of-use: 0.35 peak (17:00–22:00 Saudi time), 0.12 off-peak; export 0.07. Assumptions exclude VAT, billing tiers, fixed fees, capital costs and battery degradation.
- No grid charging or battery export. No simultaneous charge/discharge or import/export. Annual final SoC and inventory-adjusted cost are reported; equal final SoC is not imposed.

## Results export
Select Methodology & exports after a simulation. Export weather data, both controller time series, and their summary comparison. File names distinguish flat and time-of-use scenarios.

## Project files
- `app.py` — Streamlit dashboard
- `engine.py` — system model, forecasting and dispatch
- `prepare_inputs.py` — data preparation
- `Load_Demand.csv` — synthetic residential demand
- `requirements.txt` — Python dependencies
- `Dockerfile`, `worker.mjs`, `wrangler.jsonc`, `package.json` — deployment configuration
