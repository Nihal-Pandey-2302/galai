"""A virtual serial cable: two pseudo-terminals joined back to back (Linux, macOS).

What `socat -d -d pty,raw,echo=0 pty,raw,echo=0` gives, without socat: the
meter serves Modbus RTU on one end, the gateway opens the other, and the bytes
cross as they would over an RS-485 pair. Used by `galai rig --rtu auto` and
the RTU test.
"""

import os
import select
import threading
import tty


class PtyPair:
    def __init__(self):
        self._m1, s1 = os.openpty()
        self._m2, s2 = os.openpty()
        for fd in (self._m1, self._m2, s1, s2):
            tty.setraw(fd)
        self.a, self.b = os.ttyname(s1), os.ttyname(s2)
        self._slaves = (s1, s2)                 # held open so the ends stay alive between opens
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._pump, name="pty-pair", daemon=True)
        self._thread.start()

    def _pump(self) -> None:
        other = {self._m1: self._m2, self._m2: self._m1}
        while not self._stop.is_set():
            r, _, _ = select.select(list(other), [], [], 0.1)
            for fd in r:
                try:
                    data = os.read(fd, 4096)
                except OSError:
                    continue
                if data:
                    os.write(other[fd], data)

    def close(self) -> None:
        self._stop.set()
        self._thread.join(1)
        for fd in (self._m1, self._m2, *self._slaves):
            try:
                os.close(fd)
            except OSError:
                pass
