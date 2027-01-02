import json
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import Mock,patch

import model_warmup as warm

SIZE=3000*warm.MIB
EMPTY={"models":[]}
READY={"models":[{"name":warm.MODEL}]}


class WarmupTests(unittest.TestCase):
    def setUp(self):
        self.stop=Event()
        self.check=self.mock("check_model",return_value=SIZE)
        self.ac=self.mock("psutil.sensors_battery",return_value=None)
        self.cpu=self.mock("psutil.cpu_percent",return_value=12)
        self.memory=self.mock("psutil.virtual_memory",return_value=Mock(available=SIZE+warm.RESERVE))
        self.connection=self.mock("http.client.HTTPConnection")
        self.settings=tempfile.TemporaryDirectory()
        self.addCleanup(self.settings.cleanup)
        self.path=Path(self.settings.name)/"Stark"/"test.txt"

    def mock(self,name,**kwargs):
        context=patch("model_warmup."+name,**kwargs)
        self.addCleanup(context.stop)
        return context.start()

    def serve(self,*values):
        response=self.connection.return_value.getresponse.return_value
        response.status=200
        response.read.side_effect=[json.dumps(value).encode() for value in values]

    def test_preload_is_empty_local_bounded_and_confirmed(self):
        self.serve(EMPTY,EMPTY,{"done":True},READY)
        self.assertIn("loaded in",warm.prepare(self.stop,Mock()))
        self.check.assert_called_once_with("http://127.0.0.1:11434",warm.MODEL)
        for call in self.connection.call_args_list:
            self.assertEqual(call.args,("127.0.0.1",11434))
        requests=self.connection.return_value.request.call_args_list
        self.assertEqual([x.args[:2] for x in requests],[("GET","/api/ps"),("GET","/api/ps"),
                                                       ("POST","/api/chat"),("GET","/api/ps")])
        self.assertEqual(json.loads(requests[2].args[2]),
                         warm.chat({"model":warm.MODEL,"messages":[],"stream":False,"keep_alive":"3m"}))

    def test_no_displacement_or_lease_extension(self):
        for value in (READY,{"models":[{"name":"other"}]},None):
            with self.subTest(value=value):
                self.serve(value)
                warm.prepare(self.stop,Mock())
        self.serve(EMPTY,READY)
        self.assertIn("changed",warm.prepare(self.stop,Mock()))
        for call in self.connection.return_value.request.call_args_list:
            self.assertEqual(call.args[0],"GET")

    def test_preflight_aborts_without_loading(self):
        self.serve(EMPTY,EMPTY,EMPTY,EMPTY,EMPTY,EMPTY)
        self.ac.return_value=Mock(power_plugged=False)
        self.assertIn("battery",warm.prepare(self.stop,Mock()))
        self.ac.return_value=None
        self.cpu.return_value=65
        self.assertIn("busy",warm.prepare(self.stop,Mock()))
        self.cpu.return_value=5
        self.memory.return_value=Mock(available=SIZE+warm.RESERVE-1)
        self.assertIn("low",warm.prepare(self.stop,Mock()))
        self.memory.side_effect=[Mock(available=SIZE*2),Mock(available=SIZE)]
        self.assertIn("low",warm.prepare(self.stop,Mock()))
        self.check.return_value=None
        self.assertIn("unknown",warm.prepare(self.stop,Mock()))
        self.check.side_effect=warm.AssistantError("remote")
        self.assertIn("unavailable",warm.prepare(self.stop,Mock()))
        self.assertTrue(all(r.args[0]=="GET" for r in self.connection.return_value.request.call_args_list))

    def test_stop_before_post(self):
        self.serve(EMPTY,EMPTY)
        warm.prepare(self.stop,lambda _:self.stop.set())
        self.assertTrue(all(r.args[0]=="GET" for r in self.connection.return_value.request.call_args_list))

    def test_default_off_persistent_and_cancellable(self):
        setting=warm.Warmup(self.path)
        setting.start()
        self.assertIsNone(setting.thread)
        self.assertFalse(self.path.exists())
        self.check.assert_not_called()
        self.serve(READY)
        setting.configure(True)
        setting.thread.join(2)
        self.assertEqual(setting.status,"already loaded")
        reopened=warm.Warmup(self.path)
        self.assertTrue(reopened.on)
        reopened.start(delay=5)
        thread=reopened.thread
        reopened.start()
        self.assertIs(reopened.thread,thread)
        reopened.configure(False)
        thread.join(1)
        self.assertFalse(thread.is_alive())
        self.assertFalse(warm.Warmup(self.path).on)
        self.check.assert_called_once()

    def test_single_flight_and_late_status(self):
        started,release=Event(),Event()
        def slow(*args):
            started.set()
            release.wait(3)
            return SIZE
        self.check.side_effect=slow
        setting=warm.Warmup(self.path)
        try:
            setting.configure(True)
            self.assertTrue(started.wait(2))
            self.assertEqual(warm.prepare(Event(),Mock()),"already preparing")
            setting.stop()
            self.assertEqual(setting.status,"stopped")
        finally:
            release.set()
            setting.thread.join(2)
        self.assertEqual(setting.status,"stopped")
        self.connection.return_value.request.assert_not_called()

    def test_unconfirmed_or_unavailable(self):
        self.serve(EMPTY,EMPTY,{"done":True},EMPTY)
        self.assertIn("unconfirmed",warm.prepare(self.stop,Mock()))
        self.connection.return_value.request.side_effect=ConnectionRefusedError()
        self.assertIn("unavailable",warm.prepare(self.stop,Mock()))
