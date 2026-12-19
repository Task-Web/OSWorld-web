"""Verify the local Rental release bundle and assemble the offline voice service."""
import argparse
import json
import subprocess
from pathlib import Path


VOICE = Path(__file__).resolve().parents[1] / "rental_workplace_suite/voice"


def prepare(tag):
    images = json.loads(Path(__file__).with_suffix(".json").read_text())
    for ref, accepted in images.items():
        image = json.loads(subprocess.check_output(["docker", "image", "inspect", ref]))[0]
        if image["Id"] not in accepted or image["Architecture"] != "amd64":
            raise ValueError("Unexpected local image: " + ref)
    for ref in images:
        name = ref.split("/")[-1].split(":")[0]
        if name == "voice-base":
            subprocess.run([
                "docker", "build", "--network=none", "--platform=linux/amd64",
                "--provenance=false", "-t", f"osworld-web-local/rental-phone:{tag}",
                "-f", "-", str(VOICE),
            ], input=f"""FROM {ref}
COPY agi.py /usr/local/bin/rental-ivr
RUN chmod 755 /usr/local/bin/rental-ivr
CMD ["asterisk","-f","-g","-vv"]
""", text=True, check=True)
        else:
            subprocess.run(["docker", "tag", ref, f"osworld-web-local/rental-{name}:{tag}"], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default="dev", help="Local tag for all twelve auxiliary images")
    prepare(parser.parse_args().tag)
