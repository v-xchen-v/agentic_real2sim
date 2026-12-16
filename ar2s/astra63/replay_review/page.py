"""Self-contained controls/data with local synchronized MP4 assets."""
import json
from pathlib import Path


def write_page(output,timeline,events,traces,render,run):
    value={'timeline':timeline,'events':events,'traces':traces,'render':render,'run':{'numerical_budget_status':run['numerical_budget_status']}}
    payload=json.dumps(value,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    source=Path(__file__).with_name('viewer.html').read_text()
    (output/'index.html').write_text(source.replace('__REVIEW_DATA__',payload))
