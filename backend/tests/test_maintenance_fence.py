from lantern.db import engine
from lantern.jobs.worker import _maintenance_paused, schedule
from lantern.services.maintenance_fence import begin, end, is_active


def test_maintenance_fence_pauses_scheduler(database):
    with engine().begin() as db:
        assert not is_active(db)
        begin(db, "test")
    assert _maintenance_paused()
    assert schedule() == 0
    with engine().begin() as db:
        end(db)
    assert not _maintenance_paused()
