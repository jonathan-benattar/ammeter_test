import logging
import os
from datetime import datetime

class TestLogger:
    """
    Logger for one test, writing to results/logs/<timestamp>_<test_name>.log.
    Warnings and errors are also shown on the console.
    """
    # Format of each line in the log file.
    _FILE_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"

    def __init__(self, test_name: str, level: str = "INFO"):
        self._test_name = test_name
        # Lowest level written to the log file (logging.level in config.yaml).
        self._level = level
        self.logger = self._setup_logger()

    def _setup_logger(self) -> logging.Logger:
        """
        הגדרת הלוגר עם פורמט מותאם וכתיבה לקובץ
        """
        # יצירת תיקיית הלוגים
        log_dir = "results/logs"
        os.makedirs(log_dir, exist_ok=True)

        # הגדרת שם הקובץ עם תאריך ומזהה הבדיקה
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_file = f"{log_dir}/{timestamp}_{self._test_name}.log"

        # הגדרת הלוגר
        logger = logging.getLogger(f"test_{self._test_name}")
        logger.setLevel(self._level)

        # The supplied code built the file name but attached no handler, so
        # nothing was written. Add the handlers only once per logger name, so
        # creating the same logger twice does not write every line twice.
        if not logger.handlers:
            # UTF-8 on every system, so readings such as "Ω" can be logged.
            file_handler = logging.FileHandler(log_file, encoding="utf-8")
            file_handler.setFormatter(logging.Formatter(self._FILE_FORMAT))
            logger.addHandler(file_handler)

            # The console shows only problems, so it does not bury the report.
            console_handler = logging.StreamHandler()
            console_handler.setLevel(logging.WARNING)
            console_handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
            logger.addHandler(console_handler)

        return logger

    def info(self, message: str):
        self.logger.info(message)

    def error(self, message: str):
        self.logger.error(message)

    def debug(self, message: str):
        self.logger.debug(message)

    def warning(self, message: str):
        self.logger.warning(message) 