"""Launch a disposable HTTP service and exercise it over loopback."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen


def verify(folder):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    clock = folder / "date"
    clock.write_text("2027-01-01")
    env = dict(os.environ, DB=str(folder/"demo.db"), DEMO_CLOCK=str(clock),
               PORT=str(port), HOST="127.0.0.1", PRICE_FILE="")
    print("Starting python server.py with a temporary database and test clock")
    proc = subprocess.Popen([sys.executable, "server.py"], env=env, stderr=subprocess.DEVNULL)

    def api(path, key=None, msg=None):
        headers = {"X-User": "anshul", "Content-Type": "application/json"}
        if key:
            headers["Idempotency-Key"] = key
        body = json.dumps({"message":msg}).encode() if msg else None
        with urlopen(Request(base+path, body, headers), timeout=4) as resp:
            return json.load(resp)

    def chat(key, msg):
        print(f"POST /chat   [{key}]   {msg}")
        result = api("/chat", key, msg)
        print(result["reply"])
        return result

    try:
        for _ in range(100):
            try:
                print("GET /health ", api("/health"))
                break
            except OSError:
                time.sleep(.05)
        else:
            raise RuntimeError("Startup failed")
        print("\n# Ask about gold")
        assert chat("question", "Is gold a good investment right now?")["intent"] == "education"
        assert chat("quote", "How much gold can I buy for 500 rupees?")["grams"] == "0.0625"
        print("\n# Confirm once and replay the same request")
        buy = chat("buy", "Buy gold worth 333.33 rupees")
        receipt = chat("pay", buy["confirm"])
        assert receipt["grams"] == "0.0417"
        assert chat("pay", buy["confirm"]) == receipt
        assert len(api("/ledger")) == 1
        print("GET /ledger   1 entry after replay   |   INR 333.33   |   0.0417 g")
        print("\n# Schedule a monthly purchase")
        sip = chat("setup", "Start a SIP of Rs 500 in gold every month from the 31st")
        assert chat("create", sip["confirm"])["plan"] == 1
        print("GET /plans ", api("/plans")[0])
        print("\n# Advance the test clock and wait for the scheduler")
        dates = ["2027-01-31", "2027-02-28", "2027-03-31"]
        for i, day in enumerate(dates, 2):
            temp = folder/"next"
            temp.write_text(day)
            temp.replace(clock)
            for _ in range(80):
                ledger = api("/ledger")
                if len(ledger) == i:
                    break
                time.sleep(.05)
            assert len(ledger) == i and ledger[-1]["due"] == day
            row = ledger[-1]
            print(f"{day}   order #{row['id']}   SIP #{row['plan']}   INR {row['inr']}   {row['grams']} g")
        assert api("/plans")[0]["due"] == "2027-04-30"
        print("GET /ledger   4 purchases   |   next scheduled date 2027-04-30")
        print("\n# Manage the existing plan")
        for action, state in [("pause", "paused"), ("resume", "active"), ("cancel", "cancelled")]:
            cmd = chat(action, action+" my SIP")["confirm"]
            assert chat(action+"-ok", cmd)["state"] == state
        print("\n# Trace one user from the audit log")
        trace = api("/trace")
        print("GET /trace    X-User: anshul")
        for e in trace:
            out = e["output"]
            label = "replay" if e["replay"] else out["intent"]
            info = "order #"+str(out["order"]) if "order" in out else out.get("state", e["input"])
            print(f"{e['seq']:02}  {e['day']}  {e['request']:<18} {label:<11} {info}")
        assert len(trace) == 16 and sum(e["replay"] for e in trace) == 1
        print("PASS   16 events   |   1 replay   |   4 unique orders")
        print("\n# Route a spoken transcript to the expenses specialist")
        expense = chat("expense", "I spent two hundred and fifty rupees on lunch")
        assert expense["specialist"] == "expenses"
        chat("save", expense["confirm"])
        assert chat("summary", "Show expenses today")["total_inr"] == "250.00"
        assert len(api("/expenses")) == 1 and len(api("/ledger")) == 4
        request = Request(base+"/reconcile", Path("sample.csv").read_bytes(),
                          {"X-User": "anshul", "Content-Type": "text/csv"})
        with urlopen(request, timeout=4) as response:
            report = json.load(response)
        print("POST /reconcile", report["counts"])
        assert report["counts"] == {"duplicate": 1, "double_charge": 1, "missing_confirmation": 1}
    finally:
        proc.terminate()
        proc.wait(timeout=5)


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True, encoding="utf-8")
    os.environ["PYTHONUTF8"] = "1"
    os.chdir(Path(__file__).resolve().parent)
    with tempfile.TemporaryDirectory() as directory:
        verify(Path(directory))
    print("\n# Run the regression suite")
    print("$ python -m unittest -v")
    subprocess.run([sys.executable, "-m", "unittest", "-v"], check=True)
