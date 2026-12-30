import logging
import time

from app.infrastructure.database.session import Sessions, check_database
from app.modules.parsing.worker import tick
from app.modules.reading.repository import recover as recover_reading
from app.modules.storage.service import cleanup
from app.modules.translation.repository import recover

from .executor import claim, execute


def main():
    check_database()
    next_cleanup = 0.0
    while True:
        try:
            if time.monotonic() >= next_cleanup:
                next_cleanup = time.monotonic() + 30
                with Sessions() as db:
                    cleanup(db)
                with Sessions.begin() as db:
                    recover(db)
                    recover_reading(db)
            tick()
            ticket = claim()
            if ticket:
                execute(*ticket)
            else:
                time.sleep(1)
        except Exception as exc:  # noqa: BLE001  单个任务异常不应终止执行器
            logging.getLogger(__name__).error("任务执行异常 %s", type(exc).__name__)
            time.sleep(2)


if __name__ == "__main__":
    main()
