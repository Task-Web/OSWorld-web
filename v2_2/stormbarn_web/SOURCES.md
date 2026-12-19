# StormBarn Product Photography & Dataset Sources

## Upstream Dataset

Product descriptions and optional product photography originate from the
**Amazon Berkeley Objects (ABO)** dataset published by Amazon.com under the
[Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/)
license (see `data/LICENSE-CC-BY-4.0.txt` and `data/provenance.json`).

- Upstream dataset index (for offline provenance reference only, never fetched at runtime):
  `https://amazon-berkeley-objects.s3.us-east-1.amazonaws.com/index.html`

## Offline Runtime Media Policy

StormBarn makes **zero external network requests** at runtime:

1. **Mounted HF / local media (`STORMBARN_MEDIA_DIR`)**: Tasks that ship a verified
   Hugging Face media bundle can mount it into the container and set
   `STORMBARN_MEDIA_DIR` (or populate `stormbarn_web/static/products/`).
   Requests to `/media/<filename>.jpg` serve the verified local JPEG bytes.
2. **Offline style illustrations**: The WebP files in `data/illustrations/` are
   synthetic illustrations made for this catalogue. They show product form and
   colour, and the storefront labels them as style illustrations. If a local
   JPEG is unavailable, a matching WebP is served for eligible listings.
   Unmatched listings show that a photo is unavailable. The service plan uses
   its SVG illustration.
