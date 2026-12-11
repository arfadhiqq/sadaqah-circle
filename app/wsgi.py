"""WSGI entry point for hosts that only run WSGI apps (for example PythonAnywhere's free plan).

    from app.wsgi import application
"""
from a2wsgi import ASGIMiddleware

from .main import app

application = ASGIMiddleware(app)
