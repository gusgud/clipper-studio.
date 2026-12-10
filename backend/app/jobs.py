"""Small DB-backed background job runner. Jobs survive restarts; identical active jobs are deduplicated."""
from __future__ import annotations

import logging
import threading

from . import pipeline
from .config import Settings
from .db import DB

log = logging.getLogger("clipper.jobs")


class JobRunner:
    def __init__(self, db: DB, cfg: Settings, analyze=None, export=None):
        self.db, self.cfg = db, cfg
        self.handlers = {"analyze": analyze or pipeline.run_analyze,
                         "export": export or pipeline.run_export}
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        self.db.requeue_running()  # crash recovery
        for i in range(self.cfg.worker_count):
            t = threading.Thread(target=self._loop, name=f"worker-{i}", daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def submit(self, project_id: str, kind: str, clip_id: str | None = None) -> int:
        jid, _ = self.db.enqueue(project_id, kind, clip_id)
        self._wake.set()
        return jid

    def _loop(self) -> None:
        while not self._stop.is_set():
            job = self.db.claim_next()
            if not job:
                self._wake.wait(timeout=2.0)
                self._wake.clear()
                continue
            self.run_one(job)

    def run_one(self, job: dict) -> None:
        jid = job["id"]

        stage = {"msg": ""}

        def progress(frac: float, msg: str = "") -> None:
            if msg and msg != stage["msg"]:
                log.info("job %s: %s", jid, msg)
            stage["msg"] = msg or stage["msg"]
            self.db.update_job(jid, progress=round(frac, 3), message=msg)

        log.info("job %s start kind=%s attempt=%s", jid, job["kind"], job["attempts"])
        try:
            self.handlers[job["kind"]](job, self.db, self.cfg, progress)
            self.db.update_job(jid, status="done", progress=1.0, error=None)
            log.info("job %s done kind=%s", jid, job["kind"])
        except pipeline.JobError as e:
            msg = pipeline.scrub(str(e))
            log.warning("job %s failed kind=%s: %s", jid, job["kind"], msg)
            self.db.update_job(jid, status="failed", error=msg)
            pipeline.on_final_failure(job, msg, self.db)
        except Exception as e:  # unexpected: retry up to MAX_ATTEMPTS
            log.exception("job %s crashed", jid)
            msg = pipeline.scrub(f"Kesalahan tak terduga pada tahap '{stage['msg'] or 'awal'}': "
                                 f"{type(e).__name__}: {e}")
            if job["attempts"] < self.cfg.max_attempts:
                self.db.update_job(jid, status="queued", error=msg, message="Mengulang...")
                self._wake.set()
            else:
                self.db.update_job(jid, status="failed", error=msg)
                pipeline.on_final_failure(job, msg, self.db)

    def retry(self, job_id: int) -> bool:
        j = self.db.job(job_id)
        if not j or j["status"] != "failed":
            return False
        self.submit(j["project_id"], j["kind"], j["clip_id"])
        return True
