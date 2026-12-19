# Fictional research-workspace portraits

These website-owned images depict fictional fixture accounts. They were generated
with the built-in imagegen tool on 2026-10-31; no real-person photograph or likeness
was supplied. They can be served by ReviewSphere's existing `/static` mount.
The chat UI consumes the existing `avatar` URL on each user and does not infer
identity from a filename or hard-code research fixture names.

| File | Fictional account | Individual prompt details |
| --- | --- | --- |
| `alex-morgan-avatar.webp` | Alex Morgan | Early-30s researcher; short dark brown curly hair; light olive skin; subtle stubble; dark green overshirt over a cream T-shirt |
| `wei-chen-avatar.webp` | Wei Chen | 50-year-old East Asian professor; salt-and-pepper hair; thin rectangular black glasses; navy cardigan and light blue shirt |
| `maya-singh-avatar.webp` | Maya Singh | 28-year-old South Asian PhD student; medium brown skin; dark wavy shoulder-length hair; round glasses; rust knit top |
| `leo-park-avatar.webp` | Leo Park | 27-year-old East Asian PhD student; straight black hair; pale blue crewneck sweater |
| `nora-alvarez-avatar.webp` | Nora Alvarez | 29-year-old Latina PhD student; tan skin; shoulder-length dark curls; olive green shirt |

Shared generation prompt: “Photorealistic, natural square profile portrait for a
fictional university research group's chat app. One person, centered tight
head-and-shoulders, face roughly 60% of frame; informal staff-directory photograph,
soft daylight, realistic skin, warm muted off-white university-office background
softly out of focus. Natural friendly expression looking into camera. No text,
logos, border, other people or real-person likeness; candid professional
photography rather than a glossy stock headshot.” Each individual detail above
was supplied in a separate generation call. Original generated PNGs are retained
without crop or retouching.

The chat ships 128-pixel WebP avatars. `thumbnails.json` records their source hashes,
deterministic resize/encoding settings and output hashes. This is delivery
resizing only; the original generated portraits are unchanged. No image
processing dependency is needed at runtime.
