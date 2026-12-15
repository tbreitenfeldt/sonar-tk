from sonartk.util import PausableClock


def test_scheduled_callback_excludes_paused_time() -> None:
    now = [100.0]
    clock = PausableClock(lambda: now[0])
    called: list[float] = []
    clock.tick()
    clock.clock.schedule_once(lambda dt: called.append(dt), 5.0)
    now[0] += 2
    clock.tick()
    clock.pause()
    clock.pause()
    now[0] += 100
    clock.tick()
    clock.resume()
    clock.resume()
    now[0] += 2.9
    clock.tick()
    assert not called
    now[0] += 0.2
    clock.tick()
    assert len(called) == 1
