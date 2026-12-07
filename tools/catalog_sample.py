"""Select/reduce an explicitly named development catalog. Defaults to dry-run."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from app.papers.maintenance import reduce_catalog

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--database',required=True,type=Path)
parser.add_argument('--target',type=int,default=300)
parser.add_argument('--backup',type=Path,help='Existing consistent full backup; required with --apply.')
parser.add_argument('--apply',action='store_true')
args=parser.parse_args()
print(json.dumps(reduce_catalog(args.database,args.target,apply=args.apply,backup_path=args.backup),ensure_ascii=False,indent=2))
