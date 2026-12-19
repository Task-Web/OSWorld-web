# TeamChat sources

The client here preserves the ResearchDesk upload and message behavior.
It includes the TeamChat frontend from website revision
`cd35e33f0202ca4051d8f9fcf159451da40c0be4` with the ResearchDesk
attachment changes and the local stylesheet and avatar fallback from
`404e44dea1217267b396899bb7295bec4109a23b`.

The client artwork, including `frontend/public/teamchat.png`, comes from
that TeamChat client. The inline avatar, workspace and attachment images
in `offline_images.py` come from TeamChat revision
`fe8294105b546bf732a5138b44f04ca1e5f3231c`. These references record
provenance only. The build reads the files in this directory.

The gated site archive is supplied separately as described in [README.md](README.md).
