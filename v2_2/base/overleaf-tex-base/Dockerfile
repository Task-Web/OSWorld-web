# On-demand heavy base image for Overleaf CE 6.3.2 + full TeX Live 2026.
# Listed under "mirrors" (not AMI-preloaded "images") in base/base-images.lock.json
# so the slim Web Companion v1 AMI stays small and only Overleaf tasks pull this
# TeX Live base on demand.
FROM docker.io/sharelatex/sharelatex:6.3.2@sha256:d17e196b04222837440b5efb2890864eb200a2e9341e434c0e6bd57a61011cbb AS tex-base
RUN DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends libarchive-tools ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*

# Keep the immutable release media in the build cache, not the final image.
FROM tex-base AS texlive-media
ARG TEXLIVE_ISO_URL=https://ftp.fau.de/ctan/systems/texlive/Images/texlive2026-20260301.iso
RUN curl --fail --location --retry 3 --retry-connrefused --retry-max-time 10800 \
      --connect-timeout 20 --max-time 3600 "$TEXLIVE_ISO_URL" -o /texlive.iso \
 && printf '%s  /texlive.iso\n' '4a9071bb567c3bdd6443378dedc8e485aea4a2f1203ec8ed7c17f6787093b9c37636a037032c0be63352e3d0bf98cf5616dab19fdcd7cb83f766b3e085b620ff' | sha512sum -c -

FROM tex-base
# Install a coherent, immutable full TeX release rather than mixing package
# generations with the upstream image's minimal distribution.
COPY texlive.profile /tmp/texlive.profile
RUN --mount=type=bind,from=texlive-media,source=/texlive.iso,target=/tmp/texlive.iso \
    mkdir /tmp/texlive-media \
 && bsdtar -xf /tmp/texlive.iso -C /tmp/texlive-media \
 && test -f /tmp/texlive-media/tlpkg/texlive.tlpdb \
 && rm -rf /usr/local/texlive/2026 \
 && /tmp/texlive-media/install-tl --repository /tmp/texlive-media --profile /tmp/texlive.profile --no-interaction \
 && /usr/local/texlive/2026/bin/x86_64-linux/tlmgr path add \
 && kpsewhich booktabs.sty \
 && kpsewhich natbib.sty \
 && kpsewhich algorithm.sty \
 && kpsewhich tikz.sty \
 && tlmgr list --only-installed > /usr/local/share/research-texlive.txt \
 && rm -rf /tmp/texlive-media /tmp/texlive.profile
