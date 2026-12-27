# Which S&P 500 stocks beat the S&P 500?

A browser tool for an individual investor. Pick a period and see which current S&P 500 members returned more than the S&P 500 Total Return index, by how much, and in what share of calendar years (or rolling 12-month windows).

It is plain HTML, CSS and JavaScript with no build step. All calculations run in the browser on static files in `data/`.

## First run: create the data

The repo starts with **no market data**, and the page says so until the workflow has run.

1. Open the **Actions** tab and choose **Update data**.
2. Click **Run workflow**, keep the default branch, and confirm.
3. When it finishes it commits `data/prices_monthly.csv`, `data/constituents.csv` and `data/meta.json`.

After that it runs every weekday evening after the US close. No API key or secret is needed.

If a run fails, the last good files stay in place and the log gives the reason. If you have checked a "past returns changed" or "price count fell" failure and the new data is right, run it again with **accept_changes** ticked.

## Where the data comes from

- **Prices:** daily adjusted closes (dividends and splits included) from Yahoo Finance through `yfinance`, stored as month-end values.
- **Benchmark:** `^SP500TR`. If it is unavailable, SPY's adjusted close is used and the page labels it as a proxy.
- **Members:** Wikipedia's [List of S&P 500 companies](https://en.wikipedia.org/wiki/List_of_S%26P_500_companies), CC BY-SA 4.0. If the refresh fails, the committed `data/constituents.csv` is used. The first copy came from [datasets/s-and-p-500-companies](https://github.com/datasets/s-and-p-500-companies), which is built from the same page. Share `constituents.csv` under the same licence.

A member with an implausible month-to-month jump is left out and named on the page. The whole update is rejected if too many members are missing, if history shrinks, or if past returns change.

## Caveats

- **Survivorship bias.** Only today's members are included. Companies that were dropped are missing, which flatters the results.
- Past returns do not predict future returns. This is not investment advice. Taxes, trading costs and fees are not modelled.
- Month-end prices miss drawdowns that recovered within a month.
- A few calendar years are a small sample. The page shows the count beside every hit rate.

## Run it locally

```sh
python3 -m http.server      # then open http://localhost:8000
node --test tests/calc.test.js

pip install -r requirements.txt
python -m unittest discover -s tests
python scripts/fetch_data.py
```

Test prices are synthetic and never written to `data/`.

## Copy on the website

`zack7891.github.io/demos/sp500/` holds a copy of the app. The website repo runs its own copy of the data script (`tools/sp500/`) every weekday, so its data stays current without a token or manual copying. Changes to the app or script here must be copied across by hand.
