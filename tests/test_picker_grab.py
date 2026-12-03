"""다른 프로그램의 열린 메뉴가 입력을 쥐고 있을 때 영역 선택기가 기다렸다가 넘겨받는지 확인한다.

picker_window.py 는 GTK3/X11 전용 별도 프로세스라, GTK4 를 쓰는 다른 테스트와 섞이지 않게
하위 프로세스에서 실행한다. X 디스플레이가 없으면 건너뛴다.
"""

import os
import subprocess
import sys
import unittest
from pathlib import Path

CHALKAK = Path(__file__).resolve().parent.parent / "chalkak"

SCRIPT = r"""
import socket, sys, time
from unittest.mock import Mock
sys.path.insert(0, sys.argv[1])
import gi
gi.require_version("Gtk", "3.0"); gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk
Gtk.init([])
import picker_ipc, picker_window as pw

def make(results):
    parent, child = socket.socketpair(type=socket.SOCK_SEQPACKET)
    picker = pw.Picker(child)
    picker.serial = 7
    picker.seat = Mock()
    picker.seat.grab.side_effect = list(results)
    window = Mock()
    picker.windows = [window]
    picker.layouts = [(Gtk.Fixed(), 800), (Gtk.Fixed(), 600)]
    return parent, picker

def run_until(predicate, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not predicate():
        GLib.MainContext.default().iteration(False)
        time.sleep(0.005)

mode = sys.argv[2]
busy, ok = Gdk.GrabStatus.ALREADY_GRABBED, Gdk.GrabStatus.SUCCESS
pw.GRAB_RETRY_MS = 5
if mode == "immediate":
    sock, p = make([ok])
    p.start_grab()
    assert p.grabbed and not p.hints and not p.grab_source
elif mode == "busy-then-free":
    sock, p = make([busy, busy, busy, ok])
    p.start_grab()
    assert not p.grabbed and len(p.hints) == 2, "모든 모니터에 안내가 떠야 한다"
    run_until(lambda: p.grabbed, 2)
    assert p.grabbed and not p.hints and not p.grab_source
    assert p.seat.grab.call_count == 4
    sock.setblocking(False)
    try:
        sock.recv(1); raise AssertionError("기다리는 동안 결과를 보내면 안 된다")
    except BlockingIOError:
        pass
elif mode == "busy-timeout":
    pw.GRAB_WAIT_SECONDS = 0.05
    sock, p = make([busy] * 1000)
    p.start_grab()
    run_until(lambda: not p.grab_source, 2)
    sock.settimeout(2)
    message, fd = picker_ipc.receive(sock)
    assert fd is None and message == {"id": 7, "error": pw.GRAB_BUSY_ERROR}, message
    assert not p.grab_source and not p.windows and not p.hints
elif mode == "closed-while-waiting":
    sock, p = make([busy] * 1000)
    p.start_grab()
    source = p.grab_source
    p.close()
    assert not p.grab_source and not p.hints
    assert not GLib.MainContext.default().find_source_by_id(source), "재시도 타이머가 남으면 안 된다"
print("OK")
"""


@unittest.skipUnless(os.environ.get("DISPLAY"), "X 디스플레이(XWayland)가 필요하다")
class PickerGrabTest(unittest.TestCase):
    def run_mode(self, mode):
        env = {**os.environ, "GDK_BACKEND": "x11"}
        result = subprocess.run([sys.executable, "-c", SCRIPT, str(CHALKAK), mode],
                                capture_output=True, text=True, env=env, timeout=30)
        self.assertIn("OK", result.stdout, result.stderr[-2000:])

    def test_immediate_grab_shows_no_hint(self):
        self.run_mode("immediate")

    def test_waits_for_busy_menu_then_takes_input(self):
        self.run_mode("busy-then-free")

    def test_gives_up_with_clear_message(self):
        self.run_mode("busy-timeout")

    def test_closing_stops_retrying(self):
        self.run_mode("closed-while-waiting")


if __name__ == "__main__":
    unittest.main()
