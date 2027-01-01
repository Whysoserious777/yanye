import logging
import time
from concurrent.futures import ThreadPoolExecutor

from app.infrastructure.database.session import Sessions, check_database
from app.modules.knowledge import worker as knowledge
from app.modules.knowledge.service import enqueue_ready
from app.modules.manuscript.repository import recover_writing
from app.modules.parsing.worker import tick
from app.modules.reading.repository import recover as recover_reading
from app.modules.research.repository import recover as recover_research
from app.modules.storage.service import cleanup
from app.modules.translation.repository import recover

from .executor import claim, execute


def main():
    check_database()
    next_cleanup = 0.0
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="knowledge")
    pending = None
    while True:
        try:
            if time.monotonic() >= next_cleanup:
                next_cleanup = time.monotonic() + 30
                with Sessions() as db:
                    cleanup(db)
                with Sessions.begin() as db:
                    recover(db)
                    recover_reading(db)
                    recover_research(db)
                    recover_writing(db)
            tick()
            if pending is None or pending.done():
                if pending:
                    finished, pending = pending, None
                    finished.result()
                with Sessions() as db:
                    enqueue_ready(db)
                work = knowledge.claim()
                pending = (
                    pool.submit(knowledge.execute, *work)
                    if work
                    else pool.submit(knowledge.cleanup)
                )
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
