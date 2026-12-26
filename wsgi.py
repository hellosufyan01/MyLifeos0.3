"""WSGI entry point for hosted deployments."""
import os

# Hosted deployments get Secure cookies and HSTS unless configured otherwise.
os.environ.setdefault("MYLIFE_ENV", "production")

from app import app as application
