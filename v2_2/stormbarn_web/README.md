# StormBarn retail catalogue

Standalone, buildless retail application. It imports no insurance or benchmark
code and requires only Python's standard library. The catalogue combines 424
real source products and licensed photos with a fictional house range. Prices,
historical stock and business activity are simulated. Source product information
is not evidence of real historical retail prices or stock.

The 542-listing catalogue includes forty-eight sourced luggage entries adapted
as fictional neighbouring products, 96 additional seasonal supplier editions
and 12 luggage-and-service kits. The seasonal editions reuse clearly
illustrative collection photographs with their existing attribution.
Titles, technical variants, manufacturers/origins and commerce records were
authored, while original acquisitions are preserved separately. See
`data/provenance.json` for changes and attribution. A shared collection name
does not identify the same manufacturer article.

Some editions change their supplier article and standard compartment capacity
over time. Effective specification revisions are retained in supplier archive
records linked from the individual product. Release dates, historical stock, contract
cartons and ordinary retail singles remain distinct. Shop article references
identify listings independently of supplier shorthand; component links use the
same public references as their individual listings.

Set `STORMBARN_MEDIA_BASE_URL` to the pinned photo mirror and run
`python -m stormbarn_web.media` from `v2_2/`. To include these
photos in the standalone image, pass the same value as its
`STORMBARN_MEDIA_BASE_URL` build argument. Transient downloads retry with
backoff, and each photo must match its pinned digest. Start the site with
`python -m stormbarn_web --bind 127.0.0.1 --port 18007`. The catalogue is read-only. There is no public
catalogue mutation, arbitrary-file handler or operator endpoint.

The website supports keyword/model search, department/brand and luggage-spec
filters, current stock filtering, current-price sorting, pagination,
product details, historical prices, dated retail availability, conditional
offers, four-product comparisons and a browser-local demonstration bag. Licensed
product photos are local. An image missing from the installed photos or an
operator-provided `STORMBARN_MEDIA_DIR` uses a labelled style illustration
where one matches the product form. The service-plan illustration uses SVG.
No external network, fonts or source-dataset account is required at runtime.
`/credits` supplies the Amazon.com / Amazon Berkeley Objects CC BY 4.0 attribution.
The first collection page includes the results for its URL filters. The
browser can show that page without sending the same search to the API again.

The collection shows the current business date, 30 September 2026. There is no
historical catalogue view or date-based collection query. Collection cards and
the collection API contain current information only. Open an individual product
to find its supplier technical archive, retail price book and branch inventory
archive. These are separately issued readable sources, with their own references,
issuer, article, effective dates and scope. Each has a UTF-8 download. The shop
listing and its download contain current information and these source links;
they do not combine all three historical ledgers into one record. They contain
no insurance answer, recommended settlement or customer ownership assertion.

`GET /api/products` returns 24 products per page and supports `q`, `category`,
`brand`, `format`, `shell`, `wheels`, `capacity`, `stock=yes`, `sort` and
`page`. `GET /api/products/{sku}` returns one product, while the `/record` suffix
downloads its current storefront record. `/records/{kind}/{reference}` displays
an individual supplier, prices or availability source; its `/download` suffix
exports only that source. Date parameters are rejected, including on
individual record URLs: the reader must interpret the dated rows. `/health` and `/__osworld_version` expose
the immutable catalogue edition, content digest and product count.

An insurance workspace can receive the downloaded record through its ordinary
supplemental-file upload. Text uploads expose their actual UTF-8 contents to
the document reader and authorized NPC recipients. Their user-supplied source
description remains separate, and upload alone does not authenticate a source.

Task assets and late private evaluation must pin this catalogue's edition and
digest independently of this application. Historical results and deployed
runtimes do not change when these development files change.
