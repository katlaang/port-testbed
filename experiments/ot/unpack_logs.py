"""Restore paired trial logs without overwriting any local work."""
from pathlib import Path
import gzip
import shutil

for path in Path(__file__).resolve().parent.rglob("*.gz"):
    out=path.with_suffix("")
    if not out.exists():
        with gzip.open(path,"rb") as source, out.open("xb") as dest:
            shutil.copyfileobj(source,dest)
