"""Pipeline tests. ALL PRICES HERE ARE SYNTHETIC FIXTURES and are only written to temp folders."""
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import fetch_data as fd

NOW = datetime(2015, 6, 10, 18, 0)
TICKERS = [f"T{chr(65 + i // 26)}{chr(65 + i % 26)}" for i in range(100)]
DAYS = pd.bdate_range("2000-01-03", "2015-06-10")
CONSTITUENTS = pd.DataFrame({"ticker": TICKERS, "name": "SYNTHETIC", "sector": "Test", "as_of": "2015-06-10"})


def series(rate=0.0003, start=10.0):
    return pd.Series([start * (1 + rate) ** i for i in range(len(DAYS))], index=DAYS)


def market(**overrides):
    prices = {t: series(0.0002 + i * 1e-6) for i, t in enumerate(TICKERS)}
    prices["^SP500TR"] = series()
    prices["SPY"] = series()
    prices.update(overrides)
    return prices


def fetcher(prices):
    def fetch(batch):
        found = {t: prices[t] for t in batch if prices.get(t) is not None}
        return pd.DataFrame(found)
    return fetch


def wiki_html(count=503, header="Symbol"):
    sectors = [f"Sector {i}" for i in range(11)]
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    names = ["BRK.B"] + ["X" + letters[i // 26] + letters[i % 26] for i in range(count - 1)]
    rows = "".join(f"<tr><td>{n}</td><td>Name, {n}</td><td>{sectors[i % 11]}</td></tr>" for i, n in enumerate(names))
    return (f"<table><tr><th>Other</th></tr><tr><td>1</td></tr></table>"
            f"<table><tr><th>{header}</th><th>Security</th><th>GICS Sector</th></tr>{rows}</table>")


class ConstituentTests(unittest.TestCase):
    def test_parses_and_converts_share_classes(self):
        frame = fd.parse_constituents(wiki_html())
        self.assertEqual(len(frame), 503)
        self.assertIn("BRK-B", set(frame["ticker"]))

    def test_rejects_short_or_unrecognised_tables(self):
        for html in (wiki_html(300), wiki_html(header="Code")):
            with self.assertRaises(fd.ValidationError):
                fd.parse_constituents(html)

    def test_failed_refresh_uses_committed_list(self):
        with mock.patch("requests.get", side_effect=OSError("offline")):
            frame = fd.refresh_constituents(fd.DATA / "constituents.csv", "2099-01-01")
        self.assertGreater(len(frame), 490)
        self.assertNotEqual(frame["as_of"].iloc[0], "2099-01-01")


class BuildTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        fd.log = lambda message: None

    def run_build(self, prices, **kwargs):
        return fd.build(self.dir, CONSTITUENTS, kwargs.pop("now", NOW), fetch=fetcher(prices),
                        sleep=lambda s: None, **kwargs)

    def assert_rejected_and_files_kept(self, prices, text):
        before = {p.name: p.read_bytes() for p in self.dir.iterdir()}
        with self.assertRaisesRegex(fd.ValidationError, text):
            self.run_build(prices)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.dir.iterdir()})

    def test_writes_month_end_rows(self):
        meta = self.run_build(market())
        self.assertEqual(meta["data_as_of"], "2015-06-10")
        self.assertEqual(meta["rows"], 15 * 12 + 6)
        self.assertEqual(meta["stocks_with_prices"], 100)
        frame = pd.read_csv(self.dir / "prices_monthly.csv", index_col="date")
        self.assertEqual(frame.index[0], "2000-01-31")
        self.assertAlmostEqual(frame.loc["2000-01-31", "INDEX"], series()["2000-01-31"], places=3)
        self.assertEqual(json.loads((self.dir / "meta.json").read_text())["status"], "ok")

    def test_repeat_run_passes_and_dividend_rescaling_is_allowed(self):
        self.run_build(market())
        self.run_build(market(TAA=series(0.0002) * 0.98))

    def test_falls_back_to_labelled_proxy(self):
        meta = self.run_build(market(**{"^SP500TR": None}))
        self.assertEqual(meta["benchmark"]["ticker"], "SPY")
        self.assertTrue(meta["benchmark"]["is_proxy"])

    def test_proxy_fallback_also_works_during_market_hours(self):
        meta = self.run_build(market(**{"^SP500TR": None}), now=datetime(2015, 6, 10, 11, 0))
        self.assertEqual(meta["benchmark"]["ticker"], "SPY")

    def test_no_benchmark_fails(self):
        self.assert_rejected_and_files_kept(market(**{"^SP500TR": None, "SPY": None}), "no benchmark")

    def test_few_missing_members_are_listed_but_many_fail(self):
        meta = self.run_build(market(TAA=None))
        self.assertEqual(meta["missing"], ["TAA"])
        self.assert_rejected_and_files_kept(market(**{t: None for t in TICKERS[:10]}), "no current price")

    def test_missed_split_is_quarantined_but_many_fail(self):
        broken = series()
        broken[DAYS >= "2010-03-15"] /= 20
        meta = self.run_build(market(TAB=broken))
        self.assertEqual(meta["quarantined"], {"TAB": "2010-03-31"})
        self.assertNotIn("TAB", pd.read_csv(self.dir / "prices_monthly.csv").columns)
        self.assert_rejected_and_files_kept(market(**{t: broken for t in TICKERS[:5]}), "unexplained price jumps")

    def test_lost_history_fails_unless_accepted(self):
        self.run_build(market())
        short = market(**{t: series(0.0002 + i * 1e-6)["2010-01-01":] for i, t in enumerate(TICKERS[:50])})
        self.assert_rejected_and_files_kept(short, "price count")
        self.run_build(short, accept_changes=True)

    def test_rewritten_history_fails(self):
        self.run_build(market())
        bumped = series()
        bumped["2008-05-01":"2008-05-31"] *= 1.5
        self.assert_rejected_and_files_kept(market(**{t: bumped for t in TICKERS[:10]}), "past returns changed")

    def test_stale_benchmark_fails(self):
        with self.assertRaisesRegex(fd.ValidationError, "no benchmark"):
            self.run_build(market(), now=datetime(2015, 8, 1, 18, 0))

    def test_unfinished_session_is_dropped(self):
        meta = self.run_build(market(), now=datetime(2015, 6, 10, 11, 0))
        self.assertEqual(meta["data_as_of"], "2015-06-09")

    def test_stocks_never_run_past_the_benchmark(self):
        meta = self.run_build(market(**{"^SP500TR": series()[:"2015-06-09"]}))
        self.assertEqual(meta["data_as_of"], "2015-06-09")

    def test_retry_recovers_from_a_failed_batch(self):
        prices, calls = market(), []

        def flaky(batch):
            calls.append(batch)
            if len(calls) == 1:
                raise OSError("rate limited")
            return fetcher(prices)(batch)
        daily = fd.download(TICKERS, flaky, lambda s: None)
        self.assertEqual(daily.shape[1], 100)


class FormatTests(unittest.TestCase):
    def test_six_significant_digits(self):
        cases = {123.456789: "123.457", 0.0123456789: "0.0123457", 100.0: "100", 12345678.0: "12345678"}
        for value, text in cases.items():
            self.assertEqual(fd.format_price(value), text)
        self.assertEqual(fd.format_price(float("nan")), "")


if __name__ == "__main__":
    unittest.main()
