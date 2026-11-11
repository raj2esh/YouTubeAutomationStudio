import os
import subprocess
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="studio-test-"))
os.environ.update({"STUDIO_STORAGE_DIR": str(_TMP / "storage"), "STUDIO_DATABASE_PATH": str(_TMP / "db" / "test.db"), "STUDIO_CONFIG_DIR": str(_TMP / "config"),
                   "STUDIO_ENABLE_WORKERS": "false", "STUDIO_RETRY_BASE_SECONDS": "0.01", "STUDIO_PROGRESS_FLUSH_SECONDS": "0"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.utils.video_utils import find_binary, run  # noqa: E402


def _migrate() -> None:
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{get_settings().database_path}")
    command.upgrade(cfg, "head")


_migrate()


@pytest.fixture(autouse=True)
def clean_db():
    from app.database import Base
    from app.services import oauth_service, settings_service
    with engine.begin() as c:
        for t in reversed(Base.metadata.sorted_tables): c.execute(t.delete())
    settings_service.reset_cipher(); oauth_service._pending.clear()
    for d in (get_settings().library_dir, get_settings().thumbnails_dir):
        for f in d.glob("*"): f.unlink()
    yield


@pytest.fixture
def db():
    s = SessionLocal()
    try: yield s
    finally: s.close()


@pytest.fixture
def client():
    from app.main import create_app
    from app.dependencies import SESSION_TOKEN
    with TestClient(create_app(start_workers=False), headers={"X-Studio-Token": SESSION_TOKEN}) as c:
        yield c


def make_video(path: Path, w: int, h: int, seconds: float = 2.0, audio: bool = True, color: str = "blue") -> Path:
    args = [find_binary("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size={w}x{h}:rate=24:duration={seconds}"]
    if audio: args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    args += ["-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast"] + (["-c:a", "aac", "-shortest"] if audio else []) + [str(path)]
    p = run(args); assert p.returncode == 0, p.stderr
    return path


@pytest.fixture(scope="session")
def sample_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("samples")
    make_video(d / "landscape.mp4", 640, 360, 2.0)
    make_video(d / "vertical.mp4", 360, 640, 2.0)
    make_video(d / "square.mp4", 480, 480, 2.0)
    (d / "notes.txt").write_text("hello")
    (d / "fake.mp4").write_bytes(b"this is not a video" * 100)
    return d
