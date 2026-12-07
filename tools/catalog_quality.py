"""Audit a named development catalog without changing papers or private data."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from app.papers.quality import evaluate_catalog

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--database',type=Path,required=True)
parser.add_argument('--target',type=int,default=300)
parser.add_argument('--gold',type=Path,default=Path(__file__).resolve().parents[1]/'backend/tests/fixtures/catalog_identity_gold.json')
args=parser.parse_args()
result=evaluate_catalog(args.database,args.target,args.gold)
print(json.dumps(result,ensure_ascii=False,indent=2))
raise SystemExit(0 if result['passed'] else 1)
