"""Credential-safe request diagnostics for Studio and Folio only."""
from flask import Flask, request
from werkzeug.serving import WSGIRequestHandler


class Application(Flask):
    def log_exception(self, exc_info):
        # A real URL may contain a bearer invitation in its path or query.
        # Keep the route pattern, method and application traceback instead.
        route = request.url_rule.rule if request.url_rule else '<unmatched>'
        self.logger.error('Exception on route %s [%s]', route, request.method, exc_info=exc_info)


class RequestHandler(WSGIRequestHandler):
    def log_request(self, code='-', size='-'):
        # Access lines expose raw credentials; application diagnostics above stay.
        pass
