import time
from pathlib import Path


def replace_with_retry(temporary: Path, target: Path, attempts: int = 10) -> None:
    for attempt in range(attempts):
        try:
            temporary.replace(target)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05 * (attempt + 1))
