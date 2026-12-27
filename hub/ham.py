"""Starts the ham program. Use: python3 ham.py <your call sign>"""
import sys

from winternet_hub.station import main

sys.exit(main(sys.argv[1:]))
