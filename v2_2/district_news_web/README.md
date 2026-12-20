# District News

District News is a small, read-only HTTP application for district bulletins. Embed `make_server(feed, host, port)` in a website deployment. The feed returns published records with `title`, `date`, and `body` strings. The caller decides what has been published. The app escapes all text and does not cache news.
