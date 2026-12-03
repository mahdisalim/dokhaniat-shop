"""Recovered regression *scenarios*. These service tests are not the missing deployment shell scripts.

Runs only repo tests in fresh processes, with databases, pytest paths and uploaded media confined to
a temporary directory. Historical scope: vendor #6/#7, fulfilment #8, shipping #9, finance #11/#12.
"""
import argparse
import os
import subprocess
import tempfile
from pathlib import Path
from phase2c_stack import ROOT, python

CASES={
    "vendor":[("auth",["tests/test_auth.py","-k","vendor"]),("vendor",["tests/test_vendor_service.py"]),
              ("catalog",["tests/test_vendor_ecosystem.py","-k","vendor or inventory"])],
    "2b":[("orders",["tests/test_delivery_returns.py","tests/test_vendor_suborders.py"]),
          ("catalog",["tests/test_vendor_ecosystem.py","-k","phase2b_delivery"])],
    "2b.1":[("catalog",["tests/test_vendor_ecosystem.py","-k","phase2b1"]),
            ("orders",["tests/test_delivery_returns.py","-k","phase2b1"])],
    "3a":[("catalog",["tests/test_phase3_commission.py"]),("orders",["tests/test_phase3a_payments.py"]),
          ("payments",["tests/test_phase3a_flow.py"]),("vendor",["tests/test_phase3a_rates.py"])],
    "3b":[("orders",["tests/test_phase3b_settlement.py"]),("payments",["tests/test_phase3b_ledger.py"]),
          ("vendor",["tests/test_phase3b_finance.py"])],
}


def run(groups,fail):
    with tempfile.TemporaryDirectory(prefix="reconstructed-smokes-") as work:
        for group in groups:
            for index,(service,selection) in enumerate(CASES[group]):
                path=Path(work)/group/service
                path.mkdir(parents=True,exist_ok=True)
                env={k:os.environ[k] for k in ("PATH","LANG","LD_LIBRARY_PATH") if k in os.environ}
                env.update(PYTHONPATH=".",TMPDIR=str(path),MEDIA_ROOT=str(path/"media"),VENDOR_MEDIA_DIR=str(path/"vendor"),
                           DATABASE_URL="sqlite+pysqlite:///:memory:",JWT_SECRET="test-secret")
                subprocess.run([python(service),"-m","pytest","-q","--disable-warnings","-p","no:cacheprovider",
                               "--basetemp",str(path/"pytest"),*selection],cwd=ROOT/"services"/service,env=env,check=True)
                if fail: raise RuntimeError("injected fixture failure")
            print("PASS reconstructed scenarios",group,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--group",action="append",choices=CASES);p.add_argument("--exercise-failure",action="store_true")
    args=p.parse_args()
    try: run(args.group or CASES,args.exercise_failure)
    except RuntimeError as err:
        if not args.exercise_failure or str(err)!="injected fixture failure": raise
        print("PASS injected failure cleanup")
