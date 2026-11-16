import logging
import os


def getLogger(name: str) -> logging.Logger:
    logging.basicConfig(
        level=os.environ.get("DEEPIO_LOG", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    return logging.getLogger(name)
