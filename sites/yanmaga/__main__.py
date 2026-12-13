import logging

from sites.yanmaga.scraper import main

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
main()
