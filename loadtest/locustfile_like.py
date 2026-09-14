import json
import os
from pathlib import Path

from gevent.event import Event
from gevent.lock import Semaphore
from locust import HttpUser, between, task
from locust.exception import StopUser

state_path = Path(os.environ["LOADTEST_STATE"])
state = json.loads(state_path.read_text())
user_ids: list[int] = state["user_ids"]
restaurant_id: int = state["restaurant_id"]
mode = os.environ["LOADTEST_MODE"]

_assignment_lock = Semaphore()
_release_requests = Event()
_assigned = 0


class RestaurantLikeUser(HttpUser):
    wait_time = between(0, 0)

    def on_start(self) -> None:
        global _assigned
        with _assignment_lock:
            if _assigned >= len(user_ids):
                raise RuntimeError(
                    "Locust recebeu mais usuários do que o estado preparado"
                )
            self.user_id = user_ids[_assigned]
            _assigned += 1
            if _assigned == len(user_ids):
                _release_requests.set()
        if not _release_requests.wait(timeout=15):
            raise RuntimeError("barreira de início do Locust expirou")

    @task
    def like_once(self) -> None:
        path = (
            f"/restaurants/{restaurant_id}/like"
            if mode == "safe"
            else f"/restaurants/{restaurant_id}/unsafe-like"
        )
        with self.client.post(
            path,
            json={"user_id": self.user_id},
            name=f"{mode} restaurant like",
            catch_response=True,
        ) as response:
            if response.status_code != 201:
                response.failure(f"status inesperado: {response.status_code}")
        raise StopUser()
