from contextlib import redirect_stdout
import json
from run_ot_shadow import main
import sys
seed=int(sys.argv[1])
with open(f'{seed}.json','x') as f,redirect_stdout(f):
    rows=main(seed)
with open(f'{seed}.jsonl','x') as f:
    for row in rows:
        print(json.dumps(row), file=f)
