# Facebook Marketplace synthetic resale mock

An English, standalone HTML/CSS/JavaScript mock for the ticket resale scenario.
Search, mixed community posts, listing/note details, saved items and seller
conversations work without a real social account. Each feed has 24 everyday
posts with distinct local photos; initial cards load in batches and more appear
on scroll or through the accessible Show more control. Ticket posts are mixed
with community content and can appear dynamically after their concert opens.

Ticket conversations and protected quotes use the authoritative Eventix ledger.
A quote is not a hold. The buyer reviews and accepts the current full quote on
Eventix for Bruno or Ticketmaster for Taylor. Actual purchase, quota and stock
checks happen there. Unsuitable listings and simulated deposit scams are
intentional; saving or following a seller never establishes trust. Community
messages do not create ticket orders.

The task's companion adapter serves this frontend and its scoped public API.
The included nginx/Compose files are optional external/local-development
examples; they do not change the dev server's production deployment.

Photo and clip sources are recorded in [the media credits](photo-credits.html).

The visual structure was studied from the MIT-licensed jhony-v/facebook-clone
and Ma-YongJian/HongShu-Ui projects; their authentication and service backends are
not imported. No real social messages or purchases are sent.
