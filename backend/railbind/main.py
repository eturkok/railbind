import os

if os.getenv("RB_MODE") == "worker":
    from .worker import create_worker
    app = create_worker()
else:
    from .api import create_app
    app = create_app()
