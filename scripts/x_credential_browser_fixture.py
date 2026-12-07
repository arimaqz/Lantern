"""Apply synthetic queued credentials in disposable browser tests; never invoke Docker."""
import os

from lantern.jobs.x_credentials import run_once

if not os.environ.get('DATABASE_URL','').rsplit('/',1)[-1].startswith('lantern_test_browser_'):
    raise SystemExit('Disposable browser test database required')
if not os.environ.get('LANTERN_SOCIAL_DIR'):
    raise SystemExit('Explicit synthetic social directory required')
if not run_once(reload=lambda:None):
    raise SystemExit('No synthetic credential job was queued')
