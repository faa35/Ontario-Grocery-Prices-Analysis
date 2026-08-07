"""
03_download_predictors.py -- fetch the predictor variables for the project.

The two StatCan grocery-price tables are NOT downloaded here: they are already
in the repository (`18100002-eng (1)/` and `18100245-eng/`), because the
earlier notebooks read them directly.  This script only fetches the X
variables, organised in the three themes.

    ECONOMIC
      fuel   Ontario fuel price survey (weekly; diesel + regular unleaded)
      fx     CAD/USD exchange rate, FRED DEXCAUS (daily)
      cpi    StatCan 18-10-0004 via the Web Data Service API:
             Ontario energy CPI and Ontario all-items-excluding-food-and-energy

    CLIMATE
      power  NASA POWER daily weather for Toronto (43.6532 N, -79.3832 W)
      pdsi   NOAA climdiv statewide Palmer Drought Severity Index (all states)
      mei    NOAA PSL Multivariate ENSO Index v2

    GEOPOLITICAL
      gpr    Iacoviello Geopolitical Risk index (GPR, GPRC_CAN)
      epu    Canada Economic Policy Uncertainty index

Note on EPU: policyuncertainty.com publishes it as an Excel file whose layout
changes from time to time.  FRED mirrors the identical series as CANEPUINDXM
in a stable two-column CSV, so that is used instead.

Usage:
    python 03_download_predictors.py            # download whatever is missing
    python 03_download_predictors.py --force    # re-download everything
    python 03_download_predictors.py fuel mei   # only the named sources
"""
import json
import re
import sys
import time
from pathlib import Path

import requests

RAW = Path('data_raw')
HEADERS = {'User-Agent': 'Mozilla/5.0 (CMPT 353 course project)'}
TIMEOUT = 180
RETRIES = 4          # public data APIs time out fairly often
BACKOFF = 5          # seconds, doubled after each failed attempt

WDS = 'https://www150.statcan.gc.ca/t1/wds/rest'
CPI_PID = 18100004
CPI_GEO = 'Ontario'
CPI_PRODUCTS = ['Energy', 'All-items excluding food and energy']

TORONTO = {'latitude': 43.6532, 'longitude': -79.3832}
# The grocery series starts 1995-01, so weather from 1990 gives plenty of
# history for computing the monthly climatology the anomalies are measured
# against.
POWER_CHUNKS = [('19900101', '19991231'), ('20000101', '20091231'),
                ('20100101', '20191231'), ('20200101', '20260731')]


def with_retries(call, what):
    """Run a request, retrying on network errors with a growing delay.
    Several of these servers (FRED and NASA POWER especially) drop or time
    out connections intermittently, so a single failure means very little."""
    delay = BACKOFF
    for attempt in range(1, RETRIES + 1):
        try:
            return call()
        except (requests.exceptions.RequestException, ConnectionError) as exc:
            if attempt == RETRIES:
                raise
            print(f'  attempt {attempt}/{RETRIES} for {what} failed '
                  f'({type(exc).__name__}); retrying in {delay}s')
            time.sleep(delay)
            delay *= 2


def fetch(url, **kwargs):
    def call():
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT, **kwargs)
        resp.raise_for_status()
        return resp
    return with_retries(call, url.split('?')[0])


def post_json(url, payload):
    def call():
        resp = requests.post(url, json=payload, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        return resp
    return with_retries(call, url)


def save(path, content):
    if isinstance(content, str):
        content = content.encode('utf-8')
    path.write_bytes(content)
    print(f'  wrote {path} ({len(content):,} bytes)')


# ---------------------------------------------------------------- economic --
def download_fuel():
    """Ontario fuel price survey.  The CKAN datastore dump is tried first;
    if that endpoint is unavailable, the resource's own URL is used."""
    resource = 'e7be0af0-5021-4936-95af-b3c7aef18633'
    try:
        resp = fetch(f'https://data.ontario.ca/datastore/dump/{resource}?bom=True')
        text = resp.text
        if ',' not in text.splitlines()[0]:
            raise ValueError('datastore dump did not look like CSV')
    except Exception as exc:
        print(f'  datastore dump unavailable ({exc}); using resource_show')
        info = fetch('https://data.ontario.ca/api/3/action/resource_show',
                     params={'id': resource}).json()
        url = info['result']['url']
        print(f'  fallback URL: {url}')
        text = fetch(url).text
    save(RAW / 'ontario_fuel_prices.csv', text)


def statcan_series(pid, dimension_index, member_name, fname, latest_n=600):
    """Pull one series out of a StatCan table through the Web Data Service."""
    meta = post_json(f'{WDS}/getCubeMetadata', [{'productId': pid}]).json()[0]
    if meta.get('status') != 'SUCCESS':
        raise RuntimeError(f'getCubeMetadata failed for {pid}: {meta}')
    dims = meta['object']['dimension']
    members = {m['memberNameEn']: m['memberId']
               for m in dims[dimension_index]['member']}
    mid = resolve_member(members, member_name)

    coord_parts = ['0'] * 10
    coord_parts[0] = str(dims[0]['member'][0]['memberId'])
    coord_parts[dimension_index] = str(mid)
    coord = '.'.join(coord_parts)

    resp = post_json(f'{WDS}/getDataFromCubePidCoordAndLatestNPeriods',
                     [{'productId': pid, 'coordinate': coord,
                       'latestN': latest_n}]).json()[0]
    if resp.get('status') != 'SUCCESS':
        raise RuntimeError(f'no data returned for {pid} / {member_name}')
    points = resp['object']['vectorDataPoint']
    print(f'  {len(points)} monthly observations')
    save(RAW / fname, json.dumps({'productId': pid, 'member': member_name,
                                  'points': points}))


def download_fx():
    """CAD per USD, monthly average.

    The exchange rate has the same structural break as the grocery price
    tables: StatCan 10-10-0009 (Bank of Canada noon spot rate) was
    discontinued in April 2017 and replaced by 33-10-0163.  Neither covers
    the whole period on its own, so both are downloaded and joined in the
    cleaning notebook, after checking they agree on the months they share.

    Other sources were tried first and rejected: FRED was unreachable from
    this network, and the Bank of Canada's own Valet API only serves 2007
    onward.  Both StatCan tables carry Bank of Canada figures, so the two
    halves come from the same underlying measurement."""
    statcan_series(10100009, 1, 'United States dollar, noon spot rate, average',
                   'statcan_fx_usd_old.json')          # 1950-10 to 2017-04
    statcan_series(33100163, 1, 'U.S. dollar, monthly average',
                   'statcan_fx_usd_new.json')          # 2017-01 onward


def resolve_member(members, wanted):
    if wanted in members:
        return members[wanted]
    hits = [n for n in members if wanted.lower() in n.lower()]
    if len(hits) == 1:
        print(f'  note: "{wanted}" matched "{hits[0]}"')
        return members[hits[0]]
    raise KeyError(f'could not resolve "{wanted}" (candidates: {hits[:5]})')


def download_cpi():
    """Pull the two Ontario CPI series from the Web Data Service rather than
    downloading the whole of table 18-10-0004, which is very large."""
    meta_resp = post_json(f'{WDS}/getCubeMetadata', [{'productId': CPI_PID}])
    meta = meta_resp.json()[0]
    if meta.get('status') != 'SUCCESS':
        raise RuntimeError(f'getCubeMetadata failed: {meta}')

    dims = meta['object']['dimension']
    geos = {m['memberNameEn']: m['memberId'] for m in dims[0]['member']}
    prods = {m['memberNameEn']: m['memberId'] for m in dims[1]['member']}
    gid = resolve_member(geos, CPI_GEO)

    coords, labels = [], []
    for product in CPI_PRODUCTS:
        pid = resolve_member(prods, product)
        coord = f'{gid}.{pid}.0.0.0.0.0.0.0.0'
        coords.append({'productId': CPI_PID, 'coordinate': coord,
                       'latestN': 480})
        labels.append({'geo': CPI_GEO, 'product': product, 'coordinate': coord})

    data_resp = post_json(f'{WDS}/getDataFromCubePidCoordAndLatestNPeriods',
                          coords)
    payload = data_resp.json()
    ok = sum(1 for s in payload if s.get('status') == 'SUCCESS')
    points = sum(len(s['object']['vectorDataPoint'])
                 for s in payload if s.get('status') == 'SUCCESS')
    print(f'  CPI series: {ok}/{len(coords)} succeeded, {points} data points')
    if ok < len(coords):
        raise RuntimeError('not every CPI series was returned')
    save(RAW / 'cpi_18100004.json', json.dumps({'labels': labels,
                                                'series': payload}))


# ----------------------------------------------------------------- climate --
def download_power():
    base = ('https://power.larc.nasa.gov/api/temporal/daily/point'
            '?parameters=T2M,T2M_MAX,T2M_MIN,PRECTOTCORR,WS10M,RH2M'
            '&community=AG&longitude={longitude}&latitude={latitude}'
            '&start={start}&end={end}&format=CSV')
    for start, end in POWER_CHUNKS:
        out = RAW / f'power_toronto_{start[:4]}_{end[:4]}.csv'
        if out.exists() and '--force' not in sys.argv:
            print(f'  {out.name} already present')
            continue
        resp = fetch(base.format(start=start, end=end, **TORONTO))
        if '-END HEADER-' not in resp.text:
            raise RuntimeError(f'unexpected POWER response for {start}-{end}')
        save(out, resp.text)


def download_pdsi():
    """NOAA climdiv statewide PDSI.  The file name carries a version and a
    processing date, so the current one is read from the directory listing."""
    base = ('https://www.ncei.noaa.gov/monitoring-content/data/us/climdiv/'
            'monthly/current/')
    listing = fetch(base).text
    names = sorted(set(re.findall(r'climdiv-pdsist-v[\d.]+-\d{8}', listing)))
    if not names:
        raise RuntimeError('no climdiv-pdsist file in the directory listing')
    print(f'  current file: {names[-1]}')
    save(RAW / 'climdiv_pdsist.txt', fetch(base + names[-1]).text)


def download_mei():
    save(RAW / 'meiv2.data', fetch('https://psl.noaa.gov/enso/mei/data/meiv2.data').text)


# ------------------------------------------------------------ geopolitical --
def download_gpr():
    """Iacoviello GPR index.  The Stata export is preferred because pandas can
    read .dta without extra dependencies; the .xls is the fallback."""
    try:
        resp = fetch('https://www.matteoiacoviello.com/gpr_files/data_gpr_export.dta')
        save(RAW / 'data_gpr_export.dta', resp.content)
    except Exception as exc:
        print(f'  .dta unavailable ({exc}); trying .xls')
        resp = fetch('https://www.matteoiacoviello.com/gpr_files/data_gpr_export.xls')
        save(RAW / 'data_gpr_export.xls', resp.content)


def download_epu():
    """Canada Economic Policy Uncertainty index, from the authors' own site."""
    resp = fetch('https://www.policyuncertainty.com/media/'
                 'Canada_Policy_Uncertainty_Data.xlsx')
    if len(resp.content) < 5000:
        raise RuntimeError('EPU workbook looks too small to be valid')
    save(RAW / 'canada_epu.xlsx', resp.content)


SOURCES = {
    'fuel':  (download_fuel,  RAW / 'ontario_fuel_prices.csv'),
    'fx':    (download_fx,    RAW / 'statcan_fx_usd_new.json'),
    'cpi':   (download_cpi,   RAW / 'cpi_18100004.json'),
    'power': (download_power, RAW / 'power_toronto_2020_2026.csv'),
    'pdsi':  (download_pdsi,  RAW / 'climdiv_pdsist.txt'),
    'mei':   (download_mei,   RAW / 'meiv2.data'),
    'gpr':   (download_gpr,   RAW / 'data_gpr_export.dta'),
    'epu':   (download_epu,   RAW / 'canada_epu.xlsx'),
}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    force = '--force' in sys.argv
    RAW.mkdir(exist_ok=True)

    wanted = args or list(SOURCES)
    unknown = set(wanted) - set(SOURCES)
    if unknown:
        sys.exit(f'unknown sources: {sorted(unknown)}; choose from {list(SOURCES)}')

    results = {}
    for name in wanted:
        func, marker = SOURCES[name]
        if marker.exists() and not force:
            results[name] = 'already present'
            continue
        print(f'[{name}]')
        try:
            func()
            results[name] = 'ok'
        except Exception as exc:
            results[name] = f'FAILED: {exc}'

    print('\n=== summary ===')
    width = max(len(n) for n in results)
    for name, status in results.items():
        print(f'{name:<{width}}  {status}')
    if any(s.startswith('FAILED') for s in results.values()):
        sys.exit(1)


if __name__ == '__main__':
    main()
