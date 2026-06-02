import json
import os
import pandas as pd
import webbrowser
from pathlib import Path


DEFAULT_INDICATOR_LOG = "indicator_log.csv"
DEFAULT_HTML_OUTPUT = "indicator_chart.html"


def load_indicator_data(file_path: str = DEFAULT_INDICATOR_LOG) -> pd.DataFrame:
    """Load the indicator log CSV and normalize values for charting."""
    df = pd.read_csv(file_path, parse_dates=["date"])
    df = df.sort_values("date").reset_index(drop=True)
    df["chart_time"] = df["date"].astype("int64") // 10**6
    return df


def generate_chart_html(
    df: pd.DataFrame, output_path: str = DEFAULT_HTML_OUTPUT
) -> str:
    """Generate an HTML file with three lightweight-charts plots."""
    price_points = []
    macd_points = []
    signal_points = []
    k_points = []
    d_points = []

    for row in df.itertuples(index=False):
        time_value = int(row.chart_time)
        date_str = row.date.strftime("%Y-%m-%d %H:%M:%S")

        price_points.append(
            {"time": time_value, "value": float(row.close), "date_str": date_str}
        )

        if pd.notna(row.macd) and pd.notna(row.signal):
            macd_points.append(
                {"time": time_value, "value": float(row.macd), "date_str": date_str}
            )
            signal_points.append(
                {"time": time_value, "value": float(row.signal), "date_str": date_str}
            )

        if pd.notna(row.k) and pd.notna(row.d):
            k_points.append(
                {"time": time_value, "value": float(row.k), "date_str": date_str}
            )
            d_points.append(
                {"time": time_value, "value": float(row.d), "date_str": date_str}
            )

    # Calculate axis bounds from data
    price_values = [p["value"] for p in price_points]
    price_min = min(price_values) if price_values else 0
    price_max = max(price_values) if price_values else 1
    price_margin = (price_max - price_min) * 0.05
    price_min_axis = price_min - price_margin
    price_max_axis = price_max + price_margin

    macd_values = [p["value"] for p in macd_points] + [
        s["value"] for s in signal_points
    ]
    macd_min = min(macd_values) if macd_values else -10
    macd_max = max(macd_values) if macd_values else 10
    macd_margin = (macd_max - macd_min) * 0.1
    macd_min_axis = macd_min - macd_margin
    macd_max_axis = macd_max + macd_margin

    stoch_values = [k["value"] for k in k_points] + [d["value"] for d in d_points]
    stoch_min = min(stoch_values) if stoch_values else 0
    stoch_max = max(stoch_values) if stoch_values else 100
    stoch_margin = (stoch_max - stoch_min) * 0.05
    stoch_min_axis = max(0, stoch_min - stoch_margin)
    stoch_max_axis = min(100, stoch_max + stoch_margin)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Indicator Chart</title>
    <style>
        body {{
            margin: 0;
            padding: 0;
            font-family: Arial, sans-serif;
            background: #111;
            color: #eee;
        }}
        .container {{
            display: grid;
            grid-template-columns: 1fr;
            gap: 12px;
            padding: 12px;
        }}
        .chart-box {{
            background: #181a21;
            border: 1px solid #2c2f3b;
            border-radius: 8px;
            padding: 12px;
        }}
        .chart-title {{
            margin: 0 0 10px;
            font-size: 16px;
            font-weight: 600;
            color: #fafbff;
        }}
        .legend {{
            font-size: 14px;
            font-weight: 500;
            color: #fafbff;
            margin-bottom: 8px;
            height: 20px;
            font-family: 'Courier New', monospace;
        }}
        .chart {{
            height: 320px;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="chart-box">
            <h2 class="chart-title">Future Close Price</h2>
            <div class="legend" id="priceLegend">Price: -</div>
            <div id="priceChart" class="chart"></div>
        </div>
        <div class="chart-box">
            <h2 class="chart-title">MACD</h2>
            <div class="legend" id="macdLegend">MACD: - | Signal: -</div>
            <div id="macdChart" class="chart"></div>
        </div>
        <div class="chart-box">
            <h2 class="chart-title">Stoch RSI</h2>
            <div class="legend" id="stochLegend">%K: - | %D: -</div>
            <div id="stochChart" class="chart"></div>
        </div>
    </div>

    <script src="https://unpkg.com/lightweight-charts@4.0.0/dist/lightweight-charts.standalone.production.js"></script>
    <script>
        const priceData = {json.dumps(price_points)};
        const macdData = {json.dumps(macd_points)};
        const signalData = {json.dumps(signal_points)};
        const kData = {json.dumps(k_points)};
        const dData = {json.dumps(d_points)};

        function createChart(containerId, options) {{
            const chart = LightweightCharts.createChart(document.getElementById(containerId), options);
            return chart;
        }}

        const priceChart = createChart('priceChart', {{
            layout: {{ background: '#181a21', textColor: '#e1e8f0' }},
            grid: {{ vertLines: {{ color: '#2c2f3b' }}, horzLines: {{ color: '#2c2f3b' }} }},
            timeScale: {{ timeVisible: true, secondsVisible: false }},
            crosshair: {{ mode: LightweightCharts.CrosshairMode.Normal }},
            rightPriceScale: {{ 
                minPrice: {price_min_axis:.2f}, 
                maxPrice: {price_max_axis:.2f}, 
                autoScale: false,
                scaleMargins: {{ top: 0.1, bottom: 0.1 }}
            }},
        }});
        const priceSeries = priceChart.addLineSeries({{ color: '#4c9aff', lineWidth: 2 }});
        priceSeries.setData(priceData);
        priceChart.priceScale('right').applyOptions({{ 
            ticksVisible: true,
            scaleMargins: {{ top: 0.1, bottom: 0.1 }}
        }});
        priceChart.timeScale().fitContent();
        const priceLegend = document.getElementById('priceLegend');
        priceChart.subscribeCrosshairMove((param) => {{
            if (!param || !param.time) {{
                priceLegend.textContent = 'Price: -';
                return;
            }}
            const dataPoint = priceData.find(d => d.time === param.time);
            const timeStr = dataPoint ? dataPoint.date_str : 'N/A';
            const priceValue = param.seriesPrices.get(priceSeries);
            priceLegend.textContent = priceValue !== undefined ? `${{timeStr}} | Price: ${{priceValue.toFixed(2)}}` : `${{timeStr}} | Price: -`;
        }});

        const macdChart = createChart('macdChart', {{
            layout: {{ background: '#181a21', textColor: '#e1e8f0' }},
            grid: {{ vertLines: {{ color: '#2c2f3b' }}, horzLines: {{ color: '#2c2f3b' }} }},
            timeScale: {{ timeVisible: true, secondsVisible: false }},
            crosshair: {{ mode: LightweightCharts.CrosshairMode.Normal }},
            rightPriceScale: {{ 
                minPrice: {macd_min_axis:.2f}, 
                maxPrice: {macd_max_axis:.2f}, 
                autoScale: false,
                scaleMargins: {{ top: 0.2, bottom: 0.2 }}
            }},
        }});
        const macdSeries = macdChart.addLineSeries({{ color: '#f9a825', lineWidth: 2 }});
        const signalSeries = macdChart.addLineSeries({{ color: '#00bfa5', lineWidth: 2 }});
        macdSeries.setData(macdData);
        signalSeries.setData(signalData);
        macdChart.priceScale('right').applyOptions({{ 
            ticksVisible: true,
            scaleMargins: {{ top: 0.2, bottom: 0.2 }}
        }});
        macdChart.timeScale().fitContent();
        const macdLegend = document.getElementById('macdLegend');
        macdChart.subscribeCrosshairMove((param) => {{
            if (!param || !param.time) {{
                macdLegend.textContent = 'MACD: - | Signal: -';
                return;
            }}
            const dataPoint = macdData.find(d => d.time === param.time);
            const timeStr = dataPoint ? dataPoint.date_str : 'N/A';
            const macdValue = param.seriesPrices.get(macdSeries);
            const signalValue = param.seriesPrices.get(signalSeries);
            const macdText = macdValue !== undefined ? macdValue.toFixed(2) : '-';
            const signalText = signalValue !== undefined ? signalValue.toFixed(2) : '-';
            macdLegend.textContent = `${{timeStr}} | MACD: ${{macdText}} | Signal: ${{signalText}}`;
        }});

        const stochChart = createChart('stochChart', {{
            layout: {{ background: '#181a21', textColor: '#e1e8f0' }},
            grid: {{ vertLines: {{ color: '#2c2f3b' }}, horzLines: {{ color: '#2c2f3b' }} }},
            timeScale: {{ timeVisible: true, secondsVisible: false }},
            crosshair: {{ mode: LightweightCharts.CrosshairMode.Normal }},
            rightPriceScale: {{ 
                minPrice: {stoch_min_axis:.2f}, 
                maxPrice: {stoch_max_axis:.2f}, 
                autoScale: false
            }},
        }});
        const kSeries = stochChart.addLineSeries({{ color: '#f06292', lineWidth: 2 }});
        const dSeries = stochChart.addLineSeries({{ color: '#64b5f6', lineWidth: 2 }});
        kSeries.setData(kData);
        dSeries.setData(dData);
        stochChart.priceScale('right').applyOptions({{ 
            ticksVisible: true,
            scaleMargins: {{ top: 0.05, bottom: 0.05 }}
        }});
        stochChart.timeScale().fitContent();
        const stochLegend = document.getElementById('stochLegend');
        stochChart.subscribeCrosshairMove((param) => {{
            if (!param || !param.time) {{
                stochLegend.textContent = '%K: - | %D: -';
                return;
            }}
            const dataPoint = kData.find(d => d.time === param.time);
            const timeStr = dataPoint ? dataPoint.date_str : 'N/A';
            const kValue = param.seriesPrices.get(kSeries);
            const dValue = param.seriesPrices.get(dSeries);
            const kText = kValue !== undefined ? kValue.toFixed(2) : '-';
            const dText = dValue !== undefined ? dValue.toFixed(2) : '-';
            stochLegend.textContent = `${{timeStr}} | %K: ${{kText}} | %D: ${{dText}}`;
        }});
    </script>
</body>
</html>"""

    output_dir = Path(output_path).resolve().parent
    output_dir.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    return output_path


def open_chart(output_path: str = DEFAULT_HTML_OUTPUT) -> None:
    """Open the generated chart HTML in the default web browser."""
    full_path = Path(output_path).resolve().as_uri()
    webbrowser.open(full_path)


def main():
    df = load_indicator_data(DEFAULT_INDICATOR_LOG)
    output_path = generate_chart_html(df)
    print(f"Chart written to {output_path}")
    open_chart(output_path)


if __name__ == "__main__":
    main()
