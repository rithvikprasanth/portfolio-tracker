"""Phase 0 smoke test: is each free data source still alive and in the format we expect?

Run with:  python -m pipeline.check_sources
It prints a small sample from each source. Nothing is written to the database.
"""
import requests
import yfinance as yf

AMFI_URL = "https://www.amfiindia.com/spages/NAVAll.txt"
MFAPI_URL = "https://api.mfapi.in/mf/{scheme_code}"
HEADERS = {"User-Agent": "portfolio-tracker/0.1 (student project)"}


def check_amfi():
    """Download AMFI's NAVAll.txt and return the data rows.

    Format seen Dec 2026 (8 fields): Scheme Code; ISIN Growth; ISIN Reinvest;
    Scheme Name; Plan; Option; NAV; Date. (It used to be 6 fields, without Plan/Option.)
    """
    response = requests.get(AMFI_URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    lines = response.text.splitlines()
    print("AMFI final URL:", response.url)
    print("AMFI header   :", lines[0])
    rows = [line.split(";") for line in lines if line.count(";") == 7 and line[0].isdigit()]
    print("AMFI schemes  :", len(rows))
    return rows


def find_scheme(rows, words):
    """Return the first AMFI row whose name, plan and option contain all the given words."""
    for row in rows:
        name = " ".join(row[3:6]).lower()
        if all(word in name for word in words):
            return row
    raise LookupError(f"No scheme matched {words}")


def check_mfapi(scheme_code):
    """Fetch the NAV history for one scheme code from api.mfapi.in."""
    response = requests.get(MFAPI_URL.format(scheme_code=scheme_code), headers=HEADERS, timeout=30)
    response.raise_for_status()
    body = response.json()
    navs = body["data"]
    print("mfapi meta    :", body["meta"])
    print("mfapi rows    :", len(navs), "| newest:", navs[0], "| oldest:", navs[-1])


def check_yfinance(ticker):
    """Download the last 5 trading days for one Yahoo Finance ticker."""
    prices = yf.download(ticker, period="5d", progress=False, auto_adjust=False)
    if prices.empty:
        raise RuntimeError(f"yfinance returned no rows for {ticker}")
    print(f"yfinance {ticker}:")
    print(prices[["Close"]].tail(3).to_string())


if __name__ == "__main__":
    amfi_rows = check_amfi()
    # Pick a scheme from the AMFI file itself, so we never guess a scheme code.
    sample = find_scheme(amfi_rows, ["nifty 50 index", "direct", "growth"])
    print("AMFI sample   :", sample)
    check_mfapi(sample[0])
    check_yfinance("RELIANCE.NS")
    check_yfinance("^NSEI")
