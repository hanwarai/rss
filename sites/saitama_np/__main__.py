import logging

from sites.saitama_np.scraper import main

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
main()
