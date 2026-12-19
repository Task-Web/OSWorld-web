# Website reuse and source notices

All sites are synthetic local task environments. No Microsoft, Google,
Perplexity or real university backend is contacted by the browser.

- Organization drive: [onedrive-vercel-index](https://github.com/spencerwooo/onedrive-vercel-index),
  commit `bc82aff86de69e1e717b94b600f8ccaba6c57369`, MIT. Adapted extension,
  selection and breadcrumb utilities. The Microsoft 365 shell is task-authored;
  this is not a full copy of that Next.js application.
- Personal drive: [Google_Drive](https://github.com/mkhalidh/Google_Drive),
  commit `cf787fe60b5546933dba88e00cd3d8093e5c986a`. Copied header/sidebar/file
  CSS, adapted markup and DriveLogo polygons. README declares MIT; the snapshot
  has no standalone license file, which is recorded in the bundled notice.
- University portal: [university_portal](https://github.com/jaydipmodasiya/university_portal),
  commit `8a511c2c2ebce113b8bfba98ff0b049bace34606`, MIT. Campus photograph,
  theme CSS and navigation/hero/card structure adapted for a fictional university.
- Education site: task-authored Perplexity-style UI. Official
  [Education Pro help](https://www.perplexity.ai/help-center/en/articles/12590157-what-is-education-pro)
  informs separation of product-account email from education verification.
  The task's no-payment sponsorship and departure expiry are explicitly synthetic
  terms; they are not claims about actual Perplexity offers.

Exact source and vendored-file hashes are in ui-sources.json. Preserved and
referenced MIT notices are under static/vendor/licenses/. The public vendor files
contain no Firebase configuration, API credentials, evaluator or private gold.

## Self-hosted typography

Font files are bundled under static/vendor/fonts/ with their OFL notices and source
URLs/hashes in SOURCES.md. Google Sans and Roboto supply the Drive and MailHub
interface families; IBM Plex Sans restores FormCraft's upstream typography;
Inter restores VaultBank's upstream font and approximates Perplexity's sans-serif
UI; Source Serif 4 approximates the education marketing display face and is used
for the university's institutional headings; Poppins retains the university
template's body family. Selawik, distributed in Microsoft's referenced Winstrap
project, supplies an open replacement for Segoe UI on Linux. The Perplexity-style
fonts are open alternatives, not bundled copies of proprietary FK typefaces.
All fonts are served locally; evaluation browsers need no Google Fonts access.

## Shared Platform Services

MailHub, TeamChat, and VaultBank are served by the standardized sibling images (`osworld-web/mailhub-*`, `osworld-web/teamchat-*`, `osworld-web/vaultbank-*`) rather than fetched by an external V2 builder script.
