# concert-marketplaces

Build from the approved private website snapshot at `xlangai/osworld_v2_2_assets_gated`,
revision `e98fd463a7f4c6ec9a2f2ca23c70c6f810193bae`, path `009/companion-sites.tar.gz`. Save it as `$INPUTS/concert-marketplaces.tar.gz`.
Run from `v2_2/` with Python 3.12 or newer.
Do not commit extracted files. Runtime hosts do not fetch this snapshot.
The runner supplies the task adapter, runtime state and NPC environment at launch.

```sh
python3 scripts/build_web.py --inputs "$INPUTS" concert-marketplaces
```

Keep task snapshots and image layers private.
The archived catalog and role prompts are part of this private build. Do not mirror this image to a public registry.
