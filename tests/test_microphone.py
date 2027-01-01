"""Device and language-model failures with in-memory fixtures. No microphone access."""
from pathlib import Path
import tempfile
from threading import Event
from unittest import TestCase
from unittest.mock import Mock,patch

import numpy as np
import sounddevice as sd

from conversation import Session
import microphone as mic
import voice
import voice_consent
from voice_tasks import Scope


class Consent(TestCase):
    def test_fail_closed_on_partial_or_invalid_preference(self):
        with tempfile.TemporaryDirectory() as tmp,patch("voice_consent.location",return_value=Path(tmp)/"prefs"):
            path=voice_consent.location()
            self.assertIsNone(voice_consent.load())
            for bad in ("{}", "{", '{"local_voice":true}', " "*1026):
                path.write_text(bad)
                self.assertIsNone(voice_consent.load())
            scope=Scope(wake=True,interrupt=True)
            voice_consent.remember(scope)
            self.assertEqual(voice_consent.load(),scope)
            self.assertNotEqual(voice_consent.load(),Scope(wake=True,chat=True,interrupt=True))
            path.write_text(path.read_text().replace('"wake": true','"wake": 1'))
            self.assertIsNone(voice_consent.load())
            voice_consent.forget()
            self.assertFalse(path.exists())

    def test_app_and_tab_permissions_are_never_saved(self):
        for scope in (Scope(windows=("dummy",)),Scope(shared=True),Scope(site="https://example.org/")):
            self.assertRaises(ValueError,voice_consent.remember,scope)


class InputTests(TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        self.open=patch("sounddevice.InputStream").start()
        self.identity=patch("microphone.default_input",return_value=(1,"Default test mic")).start()
        self.denied=patch("microphone.blocked",return_value=False).start()
        self.mapper=patch("sounddevice.query_devices",return_value=dict(name="Microsoft Sound Mapper - Input")).start()
        self.cancel=Event()

    def test_changed_device_and_denied_access_never_open(self):
        with self.assertRaisesRegex(mic.AudioIssue,"changed"):
            with mic.input_stream(self.cancel,expected=(2,"Other")):
                self.fail()
        self.denied.return_value=True
        with self.assertRaisesRegex(mic.AudioIssue,"desktop apps"):
            with mic.input_stream(self.cancel):
                self.fail()
        self.open.assert_not_called()

    def test_no_device_and_busy_dont_try_random_alternatives(self):
        for code,msg in ((-9996,"No default"),(-9985,"busy")):
            self.open.reset_mock()
            self.open.side_effect=sd.PortAudioError("fixture",code)
            with self.assertRaisesRegex(mic.AudioIssue,msg) as e:
                with mic.input_stream(self.cancel):
                    self.fail()
            self.assertIn(str(code),str(e.exception))
            self.open.assert_called_once()

    def test_stop_or_disconnect_prevents_dispatch(self):
        with mic.input_stream(self.cancel) as stream:
            self.identity.return_value=(2,"New mic")
            self.assertRaisesRegex(mic.AudioIssue,"changed",stream.read,800)
        with mic.input_stream(self.cancel) as stream:
            self.cancel.set()
            self.assertRaisesRegex(mic.AudioIssue,"Stopped",stream.read,800)

    def test_stalled_or_dropped_stream(self):
        with mic.input_stream(self.cancel) as stream:
            stream.stream.read_available=0
            stream.stream.active=False
            self.assertRaisesRegex(mic.AudioIssue,"stopped returning",stream.read,800)
            stream.stream.read_available=800
            stream.stream.read.return_value=(np.ones((800,1)),True)
            self.assertRaisesRegex(mic.AudioIssue,"frames dropped",stream.read,800)

    def test_rate_conversion_on_same_device(self):
        for rate in (44100,48000):
            holder=Mock()
            holder.__enter__=Mock(return_value=holder)
            holder.__exit__=Mock(return_value=None)
            holder.read_available=rate
            holder.read.side_effect=lambda n:(np.sin(np.arange(n)*(2*np.pi*440/rate)).astype("float32")[:,None],False)
            invalid=sd.PortAudioError("invalid rate",-9997)
            self.open.reset_mock()
            self.open.side_effect=[invalid]*(2 if rate==44100 else 1)+[holder]
            with mic.input_stream(self.cancel) as stream:
                self.assertEqual(stream.rate,rate)
                data=np.concatenate([stream.read(800)[0] for _ in range(10)])
                self.assertEqual(data.shape,(8000,1))
                self.assertEqual(np.argmax(abs(np.fft.rfft(data[:,0])))*2,440)
            self.assertEqual(len({call.kwargs.get("device") for call in self.open.call_args_list}),1)
            holder.__exit__.assert_called_once()

    def test_failure_shows_actionable_cause_and_clears_session(self):
        with patch("desktop_control.last_input",return_value=1),patch("desktop_control.foreground",return_value=22):
            for error,count,expected in (
                (mic.AudioIssue(mic.DROPPED,retry=True),2,"frames dropped"),
                (mic.AudioIssue("No clear pause. Run Mic check.",retry=True),2,"Mic check"),
                (ImportError(name="onnxruntime"),1,"onnxruntime"),
                (RuntimeError("private text"),1,"Whisper recognition failed (RuntimeError)")):
                session=Session(Scope(),22,Event(),Mock())
                session.audio=Mock()
                session.audio.listen.side_effect=error
                session.run()
                self.assertIn(expected,session.reason)
                self.assertNotIn("private text",session.reason)
                self.assertEqual(session.audio.listen.call_count,count)
                self.assertTrue(session.stop.is_set())
                self.assertFalse(session.memory.results)

    def test_mic_change_ends_wake_standby(self):
        with patch("desktop_control.last_input",return_value=1):
            session=Session(Scope(wake=True),22,self.cancel,Mock())
            session.sleeping=True
            self.identity.return_value=None
            session.monitor()
            self.assertTrue(self.cancel.is_set())
            self.assertIn("changed",session.reason)

    def test_noise_timeout_is_specific_and_never_transcribed(self):
        stream=self.open.return_value.__enter__.return_value
        stream.read.return_value=(np.full((800,1),.02,np.float32),False)
        ticks=iter(range(200))
        with patch("voice.configured_model",return_value="."),patch("voice.load_while_recording"), \
                patch("voice.recognize_samples") as decode,patch("voice.time.monotonic",side_effect=ticks):
            self.assertRaisesRegex(mic.AudioIssue,"No clear pause",voice.transcribe,Event(),self.cancel,25)
        decode.assert_not_called()
