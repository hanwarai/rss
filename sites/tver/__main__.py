import logging

from sites.tver.scraper import main

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
main()
