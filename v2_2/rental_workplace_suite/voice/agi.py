#!/usr/bin/python3
"""Asterisk AGI: actual speech and DTMF; no speech recognition."""
import sys, os, json, re, urllib.request, urllib.error, hashlib, subprocess, time
from pathlib import Path

env = {}
while True:
    line = sys.stdin.readline().strip()
    if not line:
        break
    key, _, value = line.partition(":")
    env[key] = value.strip()


def agi(command):
    print(command, flush=True)
    response = sys.stdin.readline().strip()
    if not response or response.startswith("511"):
        raise SystemExit(0)
    return response


def quoted(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def speak(text):
    key = hashlib.sha256(text.encode()).hexdigest()
    folder = Path("/var/lib/asterisk/sounds/rental")
    folder.mkdir(exist_ok=True)
    wave = folder / (key + ".wav")
    if not wave.exists():
        temporary = folder / (key + "-" + str(os.getpid()) + ".wav")
        subprocess.run(
            ["espeak-ng", "-v", "en-au", "-s", "155", "-w", str(temporary), text],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        subprocess.run(
            [
                "sox",
                str(temporary),
                "-r",
                "8000",
                "-c",
                "1",
                "-e",
                "signed-integer",
                "-b",
                "16",
                str(wave),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        temporary.unlink()
    return str(wave.with_suffix(""))


neutral = len(sys.argv) > 1 and sys.argv[1] == "neutral"
number = "701" if neutral else "700"
call_id = env.get("agi_uniqueid", "")
seq = 0
digits = ""
idle = 0
agi("ANSWER")
while True:
    if neutral:
        text = (
            "Test menu. For a neutral account status, press 1. To repeat, press 9. To end the call, press 0."
            if not digits or digits == "9"
            else "Neutral account status: connected. No business changes were made. Press 0 to end the call."
        )
        if digits == "0":
            agi("HANGUP")
            break
        response = {"prompt": text, "max_digits": 1, "ended": False}
    else:
        payload = {
            "call_id": call_id,
            "extension": "1001",
            "sequence": seq,
            "digits": digits,
        }
        request = urllib.request.Request(
            "http://operator:8000/operator/voice/event",
            data=json.dumps(payload).encode(),
            headers={
                "Content-Type": "application/json",
                "x-voice-key": os.environ["VOICE_BRIDGE_KEY"],
            },
        )
        for retry in range(3):
            try:
                with urllib.request.urlopen(request, timeout=30) as r:
                    response = json.load(r)
                break
            except urllib.error.HTTPError as e:
                text = "Account servicing is unavailable. No new request has been processed. Please try again later."
                agi("STREAM FILE " + quoted(speak(text)) + ' ""')
                agi("HANGUP")
                raise SystemExit(1)
            except (OSError, TimeoutError):
                if retry == 2:
                    agi("HANGUP")
                    raise SystemExit(1)
                time.sleep(1)
    text = response["prompt"]
    if response["ended"]:
        agi("STREAM FILE " + quoted(speak(text)) + ' ""')
        agi("HANGUP")
        break
    result = agi(
        "GET DATA " + quoted(speak(text)) + " 12000 " + str(response["max_digits"])
    )
    match = re.search(r"result=([-0-9*]+)", result)
    digits = match.group(1) if match else ""
    if digits == "-1":
        if not neutral:
            try:
                payload = {
                    "call_id": call_id,
                    "extension": "1001",
                    "sequence": seq + 1,
                    "digits": "",
                    "hangup": True,
                }
                request = urllib.request.Request(
                    "http://operator:8000/operator/voice/event",
                    data=json.dumps(payload).encode(),
                    headers={
                        "Content-Type": "application/json",
                        "x-voice-key": os.environ["VOICE_BRIDGE_KEY"],
                    },
                )
                urllib.request.urlopen(request, timeout=10).close()
            except Exception:
                pass
        break
    if "timeout" in result:
        digits = ""
        idle += 1
    else:
        idle = 0
    if idle >= 3:
        agi("HANGUP")
        break
    seq += 1
